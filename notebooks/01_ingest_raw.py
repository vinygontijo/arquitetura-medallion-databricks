# Databricks notebook source
# =============================================================
# 01_ingest_batch.py · Camada Bronze · Carga incremental (batch)
# =============================================================
#
#  • staging incremental (Kimball / Inmon)               • idempotência por arquivo
#  • colunas técnicas  →  _source_file , _ingest_ts       • histórico bruto preservado
#  • SALES   ▶ tab-UTF-16   ▶ beverage_sales_raw   (partition YEAR/MONTH)
#  • CHANNEL ▶ comma-UTF-8  ▶ beverage_channel_raw
# =============================================================

from pyspark.sql import functions as F, types as T
from pathlib     import Path
import re, datetime

RAW_PATH  = "/mnt/abi/raw"
BRONZE_DB = "beverage_bronze"
spark.sql(f"CREATE DATABASE IF NOT EXISTS {BRONZE_DB}")

# ───────────────────────── helpers ────────────────────────────
def clean(c: str) -> str:
    x = re.sub(r"\s+", "_", c.strip().upper())
    x = re.sub(r"[^A-Z0-9_]", "", x)
    return "C_" + x if x[0].isdigit() else x

def rename(df):
    for o, n in [(c, clean(c)) for c in df.columns]:
        df = df.withColumnRenamed(o, n)
    return df

def list_new(path: str, log_tbl: str) -> set[str]:
    """Devolve {path} se ainda não houver registro na tabela-log."""
    if not spark.catalog.tableExists(log_tbl):
        return {path}
    seen = {r.path for r in spark.table(log_tbl).select("path").collect()}
    return set() if path in seen else {path}

def log(paths: set[str], log_tbl: str):
    if paths:
        (spark.createDataFrame([(p,) for p in paths], "path string")
              .write.format("delta").mode("append").saveAsTable(log_tbl))

def ensure_audit(table: str):
    need = {"_source_file":"string", "_ingest_ts":"timestamp"}
    have = {f.name.lower() for f in spark.table(table).schema.fields}
    miss = [f"{c} {t}" for c,t in need.items() if c not in have]
    if miss:
        spark.sql(f"ALTER TABLE {table} ADD COLUMNS ({', '.join(miss)})")

# ═══════════════════════════ SALES ════════════════════════════
SALES_FILE = f"{RAW_PATH}/abi_bus_case1_beverage_sales.csv"
sales_log  = f"{BRONZE_DB}.__files_sales"
sales_tbl  = f"{BRONZE_DB}.beverage_sales_raw"

# 🛡 A · se a tabela foi dropada mas o log ficou → limpa log para recarregar
if (not spark.catalog.tableExists(sales_tbl)) and spark.catalog.tableExists(sales_log):
    spark.sql(f"DROP TABLE {sales_log}")

sales_schema = (T.StructType()
  .add("DATE"              ,T.StringType())
  .add("CE_BRAND_FLVR"     ,T.IntegerType())
  .add("BRAND_NM"          ,T.StringType())
  .add("BTLR_ORG_LVL_C_DESC",T.StringType())
  .add("CHNL_GROUP"        ,T.StringType())
  .add("TRADE_CHNL_DESC"   ,T.StringType())
  .add("PKG_CAT"           ,T.StringType())
  .add("PKG_CAT_DESC"      ,T.StringType())
  .add("TSR_PCKG_NM"       ,T.StringType())
  .add("VOLUME_USD"        ,T.DoubleType())
  .add("YEAR"              ,T.IntegerType())
  .add("MONTH"             ,T.IntegerType())
  .add("PERIOD"            ,T.IntegerType()))

new_sales = list_new(SALES_FILE, sales_log)

if new_sales:
    (spark.read.option("sep","\t").option("header",True).option("encoding","UTF-16")
          .schema(sales_schema)
          .csv(list(new_sales))
          .transform(rename)
          .withColumn("DATE", F.to_date("DATE","M/d/yyyy"))
          .withColumn("_ingest_ts",   F.lit(datetime.datetime.utcnow()))
          .withColumn("_source_file", F.input_file_name())
          .write.format("delta").mode("append")
          .option("mergeSchema","true")
          .partitionBy("YEAR","MONTH")
          .saveAsTable(sales_tbl))
    log(new_sales, sales_log)
elif spark.catalog.tableExists(sales_tbl):
    ensure_audit(sales_tbl)

# 🛡 B · back-fill só se a tabela já existe
if spark.catalog.tableExists(sales_tbl):
    spark.sql(f"""
      UPDATE {sales_tbl}
      SET    _source_file = COALESCE(_source_file,'_legacy_load'),
             _ingest_ts   = COALESCE(_ingest_ts ,current_timestamp())
      WHERE  _source_file IS NULL OR _ingest_ts IS NULL
    """)

# ══════════════════════════ CHANNEL ═══════════════════════════
CHANNEL_FILE = f"{RAW_PATH}/abi_bus_case1_beverage_channel_group.csv"
channel_log  = f"{BRONZE_DB}.__files_channel"
channel_tbl  = f"{BRONZE_DB}.beverage_channel_raw"

if (not spark.catalog.tableExists(channel_tbl)) and spark.catalog.tableExists(channel_log):
    spark.sql(f"DROP TABLE {channel_log}")

channel_schema = (T.StructType()
  .add("TRADE_CHNL_DESC" ,T.StringType())
  .add("TRADE_GROUP_DESC",T.StringType())
  .add("TRADE_TYPE_DESC" ,T.StringType()))

new_chan = list_new(CHANNEL_FILE, channel_log)

if new_chan:
    (spark.read.option("sep",",").option("header",True).option("encoding","UTF-8")
          .schema(channel_schema)
          .csv(list(new_chan))
          .transform(rename)
          .withColumn("_ingest_ts",   F.lit(datetime.datetime.utcnow()))
          .withColumn("_source_file", F.input_file_name())
          .write.format("delta").mode("append")
          .option("mergeSchema","true")
          .saveAsTable(channel_tbl))
    log(new_chan, channel_log)
elif spark.catalog.tableExists(channel_tbl):
    ensure_audit(channel_tbl)

if spark.catalog.tableExists(channel_tbl):
    spark.sql(f"""
      UPDATE {channel_tbl}
      SET    _source_file = COALESCE(_source_file,'_legacy_load'),
             _ingest_ts   = COALESCE(_ingest_ts ,current_timestamp())
      WHERE  _source_file IS NULL OR _ingest_ts IS NULL
    """)

# ═════════════════════ Validação segura ═══════════════════════
val_sql = []
if spark.catalog.tableExists(sales_tbl):
    val_sql.append(f"""
      SELECT 'SALES' AS tabela ,
             COUNT(*)               linhas ,
             COUNT(DISTINCT _source_file) arquivos ,
             MIN(_ingest_ts) primeira_carga ,
             MAX(_ingest_ts) ultima_carga
      FROM {sales_tbl}
    """)
if spark.catalog.tableExists(channel_tbl):
    val_sql.append(f"""
      SELECT 'CHANNEL',
             COUNT(*) ,
             COUNT(DISTINCT _source_file),
             MIN(_ingest_ts),
             MAX(_ingest_ts)
      FROM {channel_tbl}
    """)
# 🛡 C · só executa se pelo menos uma das tabelas existe
if val_sql:
    spark.sql(" UNION ALL ".join(val_sql)).show(truncate=False)
