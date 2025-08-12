# Databricks notebook source
# ==============================================================
# 02_dimensional_model_incremental.py · Camada Silver
# ==============================================================

from pyspark.sql import functions as F, Window
from datetime    import date
from delta.tables import DeltaTable

BRONZE, SILVER = "beverage_bronze", "beverage_silver"
spark.sql(f"CREATE DATABASE IF NOT EXISTS {SILVER}")

# ───────────── helpers ────────────────────────────────────────
def md5_concat(cols):
    return F.md5(F.concat_ws("||", *[F.col(c).cast("string") for c in cols]))

def scd2_upsert(df_src, dim_name, bk_cols, hash_cols, sk_col):
    """
    Faz upsert SCD-2 na dimensão <dim_name> usando Delta Lake MERGE.
    """
    tbl = f"{SILVER}.{dim_name}"

    # ───── 1. 1ª carga (ou recriação) ──────────────────────────
    if not spark.catalog.tableExists(tbl):
        (df_src
           .withColumn("_hash_src",      md5_concat(hash_cols))
           .withColumn(sk_col,
                       F.row_number().over(Window.orderBy(*bk_cols)))
           .withColumn("effective_from", F.lit(date.today()))
           .withColumn("effective_to",   F.lit("9999-12-31").cast("date"))
           .withColumn("is_current",     F.lit(True))
           .write.format("delta").saveAsTable(tbl))
        return

    # ───── 2. prepara fonte e alvo ─────────────────────────────
    dim_cur   = spark.table(tbl).filter("is_current")
    src_hashed= df_src.withColumn("_hash_src", md5_concat(hash_cols))

    delta = (src_hashed.alias("s")
               .join(dim_cur.alias("d"), bk_cols, "left")
               .where("d.is_current IS NULL OR s._hash_src <> d._hash_src")
               .select("s.*"))

    if delta.isEmpty():
        return                                    # nada a fazer

    next_sk = (spark.table(tbl).agg(F.max(sk_col)).first()[0] or 0) + 1
    delta_sk= (delta
                 .withColumn(sk_col,
                       F.expr(f"{next_sk} + row_number() over (order by "
                              + ",".join(bk_cols) + ")"))
                 .withColumn("effective_from", F.lit(date.today()))
                 .withColumn("effective_to",   F.lit("9999-12-31").cast("date"))
                 .withColumn("is_current",     F.lit(True)))

    tgt  = DeltaTable.forName(spark, tbl)
    cond = " AND ".join([f"t.{c}=s.{c}" for c in bk_cols])

    (tgt.alias("t")
        .merge(delta_sk.alias("s"), cond)
        .whenMatchedUpdate(
            condition="t.is_current = true AND t._hash_src <> s._hash_src",
            set = {
                "is_current"  : F.lit(False),
                "effective_to": F.current_date()
            })
        .whenNotMatchedInsertAll()      # ← usa todas as colunas de s
        .execute())

# ═════════ 1 · dim_trade_channel ══════════════════════════════
src_chan = (spark.table(f"{BRONZE}.beverage_channel_raw")
              .select("TRADE_CHNL_DESC","TRADE_GROUP_DESC","TRADE_TYPE_DESC")
              .dropDuplicates())

scd2_upsert(src_chan,
            "dim_trade_channel",
            bk_cols  = ["TRADE_CHNL_DESC"],
            hash_cols= ["TRADE_CHNL_DESC","TRADE_GROUP_DESC","TRADE_TYPE_DESC"],
            sk_col   = "channel_sk")

# ═════════ 2 · dim_brand ══════════════════════════════════════
src_brand = (spark.table(f"{BRONZE}.beverage_sales_raw")
               .select(F.col("CE_BRAND_FLVR").cast("bigint").alias("CE_BRAND_FLVR"),
                       F.trim("BRAND_NM").alias("BRAND_NM"))
               .dropDuplicates())

scd2_upsert(src_brand,
            "dim_brand",
            bk_cols  = ["CE_BRAND_FLVR"],
            hash_cols= ["CE_BRAND_FLVR","BRAND_NM"],
            sk_col   = "brand_sk")

# ═════════ 3 · dim_date (calendário contínuo) ═════════════════
# 3 · dimensão DATE  – correção de tipo no date_add()
min_d, max_d = (spark.table(f"{BRONZE}.beverage_sales_raw")
                     .select(F.min("DATE"), F.max("DATE")).first())
n_days = (max_d - min_d).days + 1

dim_date = (spark.range(n_days)
              .withColumn(                       # ← AQUI: cast id → INT
                  "DATE",
                  F.expr(f"date_add('{min_d}', CAST(id AS INT))")
              )
              .select("DATE",
                      F.year("DATE").alias("YEAR"),
                      F.month("DATE").alias("MONTH"),
                      F.dayofmonth("DATE").alias("DAY"),
                      F.quarter("DATE").alias("QUARTER"),
                      F.date_format("DATE","EEEE").alias("WEEKDAY"))
              .withColumn(
                  "date_sk",
                  F.row_number().over(Window.orderBy("DATE")).cast("long"))
)

(dim_date.write.format("delta")
        .mode("overwrite")
        .saveAsTable(f"{SILVER}.dim_date"))


# ═════════════════ 4 · fato_sales  (append incremental) ═════════════════
# • cria a tabela caso ainda não exista
# • só carrega registros cujo DATE ainda não está na fato (append-only)
# • garante que tipos/formatos das chaves de negócio coincidem com as
#   dimensões — caso contrário o JOIN falha silenciosamente e entrega 0 linhas
# ======================================================================

spark.sql(f"""
CREATE TABLE IF NOT EXISTS {SILVER}.fact_sales (
  date_sk    BIGINT,
  brand_sk   BIGINT,
  channel_sk BIGINT,
  region     STRING,
  chnl_group STRING,
  pkg_cat    STRING,
  volume_usd DOUBLE,
  year       INT,
  month      INT
) USING DELTA
PARTITIONED BY (year, month)
""")

# ── 1. calcula o corte incremental ────────────────────────────
last_date_sk = (spark.table(f"{SILVER}.fact_sales")
                      .select(F.max("date_sk")).first()[0]) or 0

cutoff_date  = (spark.table(f"{SILVER}.dim_date")
                      .filter(F.col("date_sk") == last_date_sk)
                      .select("DATE")
                      .first())

# ── 2. fonte BRONZE com correções de tipos e espaço em branco ──
sales_src = (spark.table(f"{BRONZE}.beverage_sales_raw")
               # CE_BRAND_FLVR deve ser BIGINT (mesmo da dimensão)
               .withColumn("CE_BRAND_FLVR",
                           F.col("CE_BRAND_FLVR").cast("bigint"))
               # remove espaços p/ casar com o trim usado na dimensão brand
               .withColumn("BRAND_NM", F.trim("BRAND_NM")))

if cutoff_date:                                   # carga incremental
    sales_src = sales_src.filter(F.col("DATE") > cutoff_date.DATE)

# ── 3. joins com dimensões correntes ───────────────────────────
dim_chan_cur  = spark.table(f"{SILVER}.dim_trade_channel").filter("is_current")
dim_brand_cur = spark.table(f"{SILVER}.dim_brand").filter("is_current")
dim_date_cur  = spark.table(f"{SILVER}.dim_date")           # calendário completo

fact_inc = (sales_src.alias("s")
              .join(dim_chan_cur.alias("c"),  on="TRADE_CHNL_DESC")
              .join(dim_brand_cur.alias("b"),
                    on=["CE_BRAND_FLVR", "BRAND_NM"])
              .join(dim_date_cur.alias("d"),  on="DATE")
              .select("d.date_sk",
                      "b.brand_sk",
                      "c.channel_sk",
                      F.col("s.BTLR_ORG_LVL_C_DESC").alias("region"),
                      "s.CHNL_GROUP",
                      "s.PKG_CAT",
                      "s.VOLUME_USD",
                      "s.YEAR",
                      "s.MONTH"))

# ── 4. grava somente se há algo novo ──────────────────────────
if not fact_inc.isEmpty():
    (fact_inc.write
        .format("delta")
        .mode("append")
        .partitionBy("YEAR", "MONTH")
        .saveAsTable(f"{SILVER}.fact_sales"))
# ======================================================================
# fim – fato agora carregada corretamente
# ======================================================================


# ──────────── fim  –  sem erros de merge / window  ────────────
