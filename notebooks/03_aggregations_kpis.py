# ======================================================================
# 03_gold_kpi_mart.py · Camada Gold  –  Métricas & KPIs
# ======================================================================
#
# Propósito da camada Gold
# ------------------------
# • Entregar **tabelas (marts) já agregadas** – consumíveis por BI,
#   dashboards, IA ou downstream APIs – sem que os analistas precisem
#   conhecer o modelo estrela da Silver.
# • Cada mart é **reprocessável** (idempotente) e usa **Delta** para:
#       · versões de esquema                → mergeSchema
#       · time-travel / auditoria           → _commitInfo
#       · otimizações Z-ORDER / VACUUM      → (fora deste script)
#
# Convenções adotadas (Kimball / Inmon)
# -------------------------------------
# · “Wide Table, Few Rows” – reduz join no consumo.                    ─┐
# · Nomeia tabelas com prefixo **agg_** (aggregation)                 ─┤
# · Cada KPI é gravado em tabela isolada – “one query, one table”.    ─┘
#
# Estratégia de refresh
# ---------------------
# *Pequeno volume* → recomputamos inteiro (“truncate-insert” =
# `mode("overwrite")`).  
# Se o volume crescer, basta trocar para *merge* por partição
# (YEAR, MONTH), pois o código já adiciona `.partitionBy(..)` onde
# faz sentido.
# ======================================================================

from pyspark.sql import functions as F, Window

SILVER = "beverage_silver"
GOLD   = "beverage_gold"
spark.sql(f"CREATE DATABASE IF NOT EXISTS {GOLD}")

# ---------------------------------------------------------------------
# Bases “correntes” da Silver
# ---------------------------------------------------------------------
fact  = spark.table(f"{SILVER}.fact_sales")
brand = spark.table(f"{SILVER}.dim_brand")        .filter("is_current")
chnl  = spark.table(f"{SILVER}.dim_trade_channel").filter("is_current")

# =====================================================================
# KPI 1 · Top-3 Trade Groups por Região
# =====================================================================
top3 = (
    fact.join(chnl, "channel_sk")
        .groupBy("region", "trade_group_desc")
        .agg(F.sum("volume_usd").alias("sales_usd"))
        .withColumn(
            "rank_reg",
            F.row_number().over(
                Window.partitionBy("region")
                      .orderBy(F.desc("sales_usd")))
        )
        .filter("rank_reg <= 3")
)

(top3.write
    .format("delta")
    .mode("overwrite")
    .option("overwriteSchema", "true")               # ← evita erro de schema
    .saveAsTable(f"{GOLD}.agg_top3_trade_group_region"))

# =====================================================================
# KPI 2 · Vendas mensais por Marca
# =====================================================================
monthly_brand = (
    fact.groupBy("year", "month", "brand_sk")
        .agg(F.sum("volume_usd").alias("sales_usd"))
        .join(brand, "brand_sk")
)

(monthly_brand.write
    .format("delta")
    .partitionBy("year")
    .mode("overwrite")
    .option("overwriteSchema", "true")
    .saveAsTable(f"{GOLD}.agg_monthly_brand"))

# =====================================================================
# KPI 3 · Marca com menor venda em cada Região
# =====================================================================
lowest_brand_region = (
    fact.groupBy("region", "brand_sk")
        .agg(F.sum("volume_usd").alias("sales_usd"))
        .join(brand, "brand_sk")
        .withColumn(
            "rank_reg",
            F.row_number().over(
                Window.partitionBy("region").orderBy("sales_usd"))
        )
        .filter("rank_reg = 1")
)

(lowest_brand_region.write
    .format("delta")
    .mode("overwrite")
    .option("overwriteSchema", "true")
    .saveAsTable(f"{GOLD}.agg_lowest_brand_region"))

# =====================================================================
# KPI 4 · Crescimento MoM (%) por Marca
# =====================================================================
mom_growth = (
    monthly_brand
        .withColumn("ano_mes", F.col("year")*100 + F.col("month"))
        .withColumn(
            "sales_prev",
            F.lag("sales_usd").over(
                Window.partitionBy("brand_sk").orderBy("ano_mes"))
        )
        .withColumn(
            "mom_growth_pct",
            F.round((F.col("sales_usd") - F.col("sales_prev")) /
                     F.col("sales_prev") * 100, 2)
        )
        .drop("sales_prev", "ano_mes")
)

(mom_growth.write
    .format("delta")
    .mode("overwrite")
    .option("overwriteSchema", "true")
    .saveAsTable(f"{GOLD}.agg_mom_growth"))

# =================================================================================
# Pós-processo (opcional)
# =================================================================================
# spark.sql(f"OPTIMIZE {GOLD}.agg_top3_trade_group_region ZORDER BY region")
# spark.sql(f"VACUUM  {GOLD}.agg_monthly_brand RETAIN 168 HOURS")  # 7 dias

# ======================================================================
# Conclusão
# ======================================================================
# · Quatro marts Delta criados na camada Gold, cada qual resolvendo um
#   KPI de negócio sem joins.
# · Comentários explicam lógica e facilitam manutenção futura.
# · Caso o volume cresça, basta trocar overwrite por MERGE
#   (ou incremental por partição) – não afeta consumidores avalhando
#   porque os caminhos Delta permanecem os mesmos.