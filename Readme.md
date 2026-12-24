# Databricks engineering · Sales analytics and shared compute costs

[![Shared compute tests](https://github.com/vinygontijo/arquitetura-medallion-databricks/actions/workflows/lakehouse-chargeback.yml/badge.svg?branch=main)](https://github.com/vinygontijo/arquitetura-medallion-databricks/actions/workflows/lakehouse-chargeback.yml)

[Sales pipeline](#beverage-sales-on-azure-databricks) · [Cluster cost allocation](./lakehouse-chargeback) · [Azure deployment](#run-on-azure)

## Beverage sales on Azure Databricks

Which brand grew fastest in February, and which added the most sales in dollars? This project answers both questions with a three-stage **PySpark** workflow on **Azure Databricks**. It turns sales records and a channel lookup into a dimensional model and four **Delta Lake** tables. **Terraform** defines the workspace, compute, notebook deployment and daily job.

[Explore the notebooks](./notebooks) · [View the data model](./modelo_de_dados/modelagem.png) · [Inspect the workflow](./modules/databricks-jobs/main.tf)

## [How much did each team spend on shared compute?](./lakehouse-chargeback)

The [companion FinOps project](./lakehouse-chargeback) follows the bill for a shared cluster. Two jobs ran for 40 minutes each, yet one owes USD 35.00 and the other USD 60.01. Replay a credit, a price correction and a missing tag using synthetic billing records, then check that Spark and SQLite agree. From the repository root, run the example locally with Python 3.10+. No cloud account is needed.

```sh
python lakehouse-chargeback/chargeback.py --changed-since 2026-06-03T23:59:59Z
```

[![Allocation by time and workload weight](./lakehouse-chargeback/allocation.svg)](./lakehouse-chargeback)

[Run the example](./lakehouse-chargeback/README.md) · [Interval SQL](./lakehouse-chargeback/segments.sql) · [Spark comparison](./lakehouse-chargeback/spark_check.py) · [Test cases](./lakehouse-chargeback/test_chargeback.py)

## What the sales sample shows

**STRAWBERRY** led percentage growth at **9.37%**. **LEMON** added the most dollars, with a **$45,095.63** increase over January.

| Brand | January 2006 | February 2006 | Change in USD | Growth |
| --- | ---: | ---: | ---: | ---: |
| STRAWBERRY | $315,902.65 | $345,518.40 | +$29,615.75 | +9.37% |
| LEMON | $505,845.22 | $550,940.85 | +$45,095.63 | +8.91% |
| RASPBERRY | $392,551.70 | $409,661.52 | +$17,109.82 | +4.36% |

These figures come directly from the [sample CSVs](./data/raw). The sales file contains 16,151 rows from January 1 through March 29, 2006. January and February each have four reporting dates. March has five. Every sale matches one of the 31 distinct channel keys in the lookup file.

<details>
<summary>Reproduce the comparison locally with Python 3</summary>

Run the following commands in a shell with Git and Python 3. The calculation uses only the Python standard library.

```bash
git clone https://github.com/vinygontijo/arquitetura-medallion-databricks.git
cd arquitetura-medallion-databricks
```

```bash
python3 - <<'PY'
import csv
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

raw = Path("data/raw")
monthly = defaultdict(Decimal)
with (raw / "abi_bus_case1_beverage_sales_20210726.csv").open(
    encoding="utf-16", newline=""
) as source:
    for row in csv.DictReader(source, delimiter="\t"):
        if row["YEAR"] == "2006":
            brand = row["BRAND_NM"].strip()
            monthly[brand, int(row["MONTH"])] += Decimal(row["$ Volume"])

for brand in sorted({brand for brand, month in monthly if month == 1}):
    jan, feb = monthly[brand, 1], monthly[brand, 2]
    change = feb - jan
    print(f"{brand:12} {jan:12,.2f} {feb:12,.2f} {change:+12,.2f} {change/jan:+.2%}")
PY
```

</details>

## How the pipeline works

The [Databricks job](./infra/06_workflow.tf) runs at **03:00 UTC**. Each task waits for the previous one to succeed.

| Stage | Notebook | What happens |
| --- | --- | --- |
| Bronze | [Ingest raw files](./notebooks/01_ingest_raw.py) | Read a UTF-16 tab-separated sales file and a UTF-8 channel CSV with explicit schemas. Record each source path and ingestion time. Partition sales by year and month. |
| Silver | [Build the star schema](./notebooks/02_dimensional_model.py) | Trim brand names, deduplicate dimension inputs, build a date calendar and join sales to brand, channel and date keys. Append new dates to `fact_sales`. |
| Gold | [Calculate KPIs](./notebooks/03_aggregations_kpis.py) | Aggregate sales, rank groups within each region and compare each brand with its previous observed month using a window function. Rebuild all four reporting tables. |

![Beverage sales model showing brand, date and trade channel dimensions, the sales fact and reporting tables](./modelo_de_dados/modelagem.png)

### Query the reporting tables

All four tables live in `beverage_gold`.

| Table | Business question |
| --- | --- |
| `agg_top3_trade_group_region` | Which three trade groups sold the most in each region? |
| `agg_monthly_brand` | How much did each brand sell each month? |
| `agg_lowest_brand_region` | Which brand recorded the lowest sales in each region? |
| `agg_mom_growth` | How did each brand’s sales change relative to its previous observed month? |

Run this query after the workflow finishes to compare February growth with the local calculation.

```sql
SELECT brand_nm, ROUND(sales_usd, 2) AS sales_usd, mom_growth_pct
FROM beverage_gold.agg_mom_growth
WHERE year = 2006 AND month = 2
ORDER BY mom_growth_pct DESC
```

## Run on Azure

<details>
<summary>Provision a sandbox, run the workflow and verify the load</summary>

Use Terraform 1.8.5 or newer and an Azure identity that can manage the required resources and access the Databricks workspace. Configure credentials through your environment. Azure resources and scheduled compute can incur charges.

Before deploying, review the [cluster configuration](./infra/main.tf) and [defaults](./infra/variables.tf). The demo specifies a single-node cluster, runtime `13.3.x-scala2.12` and node type `Standard_D4pds_v6`. Check availability in your region. The [artifact module](./modules/databricks-artifacts/variables.tf) uploads the two CSVs under shorter names to `/mnt/abi/raw`. If your workspace restricts DBFS, adapt both the storage destination and the Bronze input paths first.

From the repository root, create the Terraform state storage. Review each plan before applying it.

```bash
terraform -chdir=backend-bootstrap init
terraform -chdir=backend-bootstrap plan
terraform -chdir=backend-bootstrap apply
```

Use your own backend outputs for the infrastructure configuration. These flags override the defaults without editing the tracked backend files.

```bash
terraform -chdir=infra init \
  -backend-config="resource_group_name=$(terraform -chdir=backend-bootstrap output -raw backend_rg)" \
  -backend-config="storage_account_name=$(terraform -chdir=backend-bootstrap output -raw backend_sa)" \
  -backend-config="container_name=$(terraform -chdir=backend-bootstrap output -raw backend_container)"

terraform -chdir=infra plan
terraform -chdir=infra apply
terraform -chdir=infra output workspace_url
terraform -chdir=infra output job_id
```

In Databricks, open **beverage-mvp-workflow**, select **Run now** and check all three task runs. For a fresh load of the bundled files, compare the Silver totals with the source baseline of **16,151 rows** and **$4,348,925.16**.

```sql
SELECT COUNT(*) AS sales_rows, ROUND(SUM(volume_usd), 2) AS total_usd
FROM beverage_silver.fact_sales
```

After testing, review the resources in your sandbox. Retire the workload before removing any dedicated state storage. Keep the backend while any deployment still depends on it.

</details>

## Design limits

- **File tracking** uses paths. Replacing a file at a previously logged path does not trigger another read.
- **Incremental sales** use a strict date cutoff. A sale arriving after its day has closed needs a separate backfill.
- **Dimension changes** need a second step to insert the replacement version after the current merge expires a changed row. Test that case before relying on historical reporting.
- **Monthly growth** uses the previous available row for each brand. A missing month can change the comparison period.

## Repository guide

| Path | Contents |
| --- | --- |
| [lakehouse-chargeback](./lakehouse-chargeback) | Standalone shared compute cost allocation in Python, SQL and PySpark |
| [data/raw](./data/raw) | Sales records and trade channel classifications |
| [notebooks](./notebooks) | PySpark ingestion, dimensional modeling and KPI calculations |
| [modelo_de_dados](./modelo_de_dados) | Model diagram and [schema definition](./modelo_de_dados/script_modelagem) |
| [backend-bootstrap](./backend-bootstrap) | Azure storage for Terraform state |
| [infra](./infra) | Databricks workspace, cluster, module calls and outputs |
| [modules/databricks-artifacts](./modules/databricks-artifacts) | CSV uploads and workspace notebooks |
| [modules/databricks-jobs](./modules/databricks-jobs) | Job schedule and task dependencies |
| [bootstrap.sh](./bootstrap.sh) and [requirements.txt](./requirements.txt) | Helper files. The manual setup above runs the backend first and avoids automatic approvals. |
