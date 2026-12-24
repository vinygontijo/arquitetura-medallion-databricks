# Who pays for a shared cluster?

[![Shared compute tests](https://github.com/vinygontijo/arquitetura-medallion-databricks/actions/workflows/lakehouse-chargeback.yml/badge.svg?branch=main)](https://github.com/vinygontijo/arquitetura-medallion-databricks/actions/workflows/lakehouse-chargeback.yml)

[Interval SQL](segments.sql) · [Allocation logic](chargeback.py) · [Spark comparison](spark_check.py) · [Tests](test_chargeback.py)

Two jobs each ran for 40 minutes on the same cluster. Risk used it alone for the first ten minutes. Treasury joined with three times the weight. The bill covers one hour, including ten minutes when neither team ran anything.

A split by job duration would make those two teams look identical. The allocation below puts their charges at **USD 35.00 and USD 60.01**. It also leaves the cost of missing tags and idle capacity visible.

![One hour on batch-a, split by concurrent workload weights. Risk 35.00, treasury 60.01, untagged 5.00 and idle 20.00 USD.](allocation.svg)

## Reproduce the close

Use Python 3.10+ with its built-in SQLite module. Run these commands from this directory. Both input feeds are synthetic.

```sh
python chargeback.py --changed-since 2026-06-03T23:59:59Z
python chargeback.py --as-of 2026-06-03T23:59:59Z
python chargeback.py --json
python -m unittest -v
```

The first command prints the current report and identifies the invoice lines affected since the previous close. For a first run, set `--changed-since 2026-06-01T00:00:00Z`. That baseline predates every invoice, so all three lines appear in the replay scope.

```text
Replay scope   compute-42, compute-73
compute-42 v2   USD   120.01   idle 20.00   risk 35.00   treasury 60.01   untagged 5.00
compute-73 v1   BRL    55.01   cards 27.51   risk 27.50
credit-42 v1   USD    -6.00   risk -1.50   treasury -4.50
BRL   invoiced 55.01   allocated 55.01   difference 0.00
USD   invoiced 114.01   allocated 114.01   difference 0.00
```

On June 4 the provider revised the original USD 150.01 charge down by USD 30. An owner also filled in a missing team tag on a different cluster. The BRL bill stayed at 55.01, yet its team allocations changed. Reprocessing only the updated invoice would have missed that correction.

## Where the extra cent goes

[The interval query](segments.sql) cuts a bill whenever a run starts or ends. During each slice, active teams share the cost in proportion to their combined job weights. Each bill spreads evenly over time. A rate change needs a separate line.

For the first invoice, risk gets 10 minutes alone plus one quarter of 30 shared minutes. Its effective share is 17.5 / 60. Treasury gets 30 / 60, the untagged job 2.5 / 60 and idle time 10 / 60.

[The allocator](chargeback.py) uses exact fractions and rounds once per team per line. After flooring each positive quota, treasury has the largest leftover fraction at half a cent. It gets the last cent. A tie goes to the alphabetically first team. Credits use the same rule on the absolute amount, then reverse the sign. The USD 6 credit covers only the 30 minutes when risk and treasury ran together.

## Try breaking it

- Copy [the inputs](examples) to a second directory and pass `--input path/to/copy`. Change the latest revision of `balances` to cluster `batch-a`. [The replay query](affected.sql) tracks both the old and new footprints, including overlapping credits.
- Duplicate an input row. The report stays the same. Change the price on that duplicate without bumping its revision. [Validation](snapshot.py) rejects the ambiguous history before allocating money.
- [The tests](test_chargeback.py) check 200 seeded schedules against a slower model that visits every second. They also test penny ties, negative credits, offsets that hide two broken lines, and equivalence between replacing affected lines and a full replay.

## Run the same close in PySpark

[The Spark check](spark_check.py) runs both SQL queries in a fresh Spark SQL session. It shuffles the slices by invoice line, sorts them within each partition and allocates each line with the same exact arithmetic. It compares the complete timelines, amounts, currency totals and replay scope with the SQLite result.

In a separate Python environment with Java available, run the following from this directory.

```sh
python -m pip install pyspark==3.5.6
python spark_check.py
```

Expected output on the bundled data is `Matched 3 lines, 2 currencies and 2 affected lines.` The example uses local Spark and collects only a small test result. A cluster job should write the partitioned output to storage and aggregate the control totals there. Each individual line still needs to fit in a worker’s memory.

## Data contract and Databricks notes

The CSVs are immutable revision histories. Select the highest positive revision per ID published by the inclusive cutoff. All timestamps use UTC seconds and half-open intervals `[start, end)`. A replacement charge supersedes the prior price. A credit has its own ID. Use signed 64-bit integer cents in USD or BRL. Revision numbers must also fit a signed 64-bit integer. Team slugs are lowercase, weights are positive integers up to 1,000,000 and a blank tag maps to `untagged`. Reserve `idle` for empty intervals.

The two SQL files target common SQLite and Spark SQL syntax. For a Databricks port, expose validated Delta snapshots as views with these columns.

| View | Columns |
| --- | --- |
| `bills`, `old_bills` | line_id, revision, cluster, start_s, end_s |
| `runs`, `old_runs` | run_id, revision, cluster, start_s, end_s, team, weight |

Use epoch seconds and normalize missing tags before running the queries. Keep amounts and currencies keyed by line ID in the same snapshot. For incremental publication, rebuild all allocations for each affected ID and replace the entire line atomically so obsolete team rows disappear.

The local implementation recomputes the full report and shows the replay scope separately. The two queries were tested on SQLite and local Spark 3.5.6. A managed Databricks deployment is outside this example. For dense clusters the interval join can be expensive. Profile overlapping runs per cluster before choosing partition sizes. Set weights from a documented allocation policy. This example does not collect CPU telemetry.
