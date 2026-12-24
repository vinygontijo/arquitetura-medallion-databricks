"""Cross-check the same invoice lines in local Spark and SQLite.

The input fits in memory. The interval join, impact query and per-line allocation
run in Spark. Only the small result is collected here for the comparison.
"""

from itertools import chain, groupby
from operator import attrgetter
from pathlib import Path

from pyspark.sql import SparkSession

from chargeback import ROOT, allocate, reconcile, report
from snapshot import Bill, seconds, snapshot


def stage(spark, current, prefix=""):
    bills, runs = current
    spark.createDataFrame(
        [vars(b) for b in bills.values()],
        "line_id STRING, revision LONG, cluster STRING, start_s LONG, end_s LONG, "
        "currency STRING, amount_cents LONG",
    ).createOrReplaceTempView(prefix + "bills")
    spark.createDataFrame(
        [vars(r) for r in runs.values()],
        "run_id STRING, revision LONG, cluster STRING, start_s LONG, end_s LONG, "
        "team STRING, weight LONG",
    ).createOrReplaceTempView(prefix + "runs")


def allocate_partition(rows):
    """Rows for each invoice line must be adjacent within a single partition."""
    for _, group in groupby(rows, key=attrgetter("line_id")):
        first = next(group)
        bill = Bill(first.line_id, first.revision, first.cluster, first.bill_start,
                    first.bill_end, first.currency, first.amount_cents)
        timeline = {}
        for r in chain([first], group):
            timeline.setdefault((r.start_s, r.end_s), {})[r.team] = r.weight
        yield allocate(bill, timeline)


def check(spark, folder: Path, baseline: int):
    # A separate SQL session keeps the example's views private.
    session = spark.newSession()
    session.conf.set("spark.sql.shuffle.partitions", "2")
    current = snapshot(folder)
    stage(session, current)
    stage(session, snapshot(folder, baseline, allow_empty=True), "old_")
    segments = session.sql((ROOT / "segments.sql").read_text(encoding="utf-8"))
    prices = session.table("bills").selectExpr(
        "line_id", "revision", "cluster", "start_s AS bill_start", "end_s AS bill_end",
        "currency", "amount_cents",
    )
    ordered = (segments.join(prices, "line_id")
               .repartition("line_id")
               .sortWithinPartitions("line_id", "start_s", "team"))
    lines = sorted(ordered.rdd.mapPartitions(allocate_partition).collect(), key=lambda x: x["line_id"])
    affected = session.sql((ROOT / "affected.sql").read_text(encoding="utf-8"))
    ids = [row.line_id for row in affected.collect()]
    observed = {"lines": lines, "currencies": reconcile(current[0], lines), "affected_lines": ids}
    expected = report(folder, since=baseline)
    for field, value in observed.items():
        if value != expected[field]:
            raise AssertionError(f"Spark and SQLite disagree on {field}: {value!r}")
    print(f"Matched {len(lines)} lines, {len(observed['currencies'])} currencies "
          f"and {len(ids)} affected lines.")


if __name__ == "__main__":
    app = (SparkSession.builder.master("local[2]").appName("chargeback-parity")
           .config("spark.ui.enabled", "false")
           .config("spark.ui.showConsoleProgress", "false")
           .getOrCreate())
    try:
        app.sparkContext.setLogLevel("ERROR")
        app.sparkContext.addPyFile(str(ROOT / "chargeback.py"))
        app.sparkContext.addPyFile(str(ROOT / "snapshot.py"))
        check(app, ROOT / "examples", seconds("2026-06-03T23:59:59Z"))
    finally:
        app.stop()
