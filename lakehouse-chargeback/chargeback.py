"""Generate a replayable chargeback report for shared compute."""

import argparse
import csv
import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from fractions import Fraction
from pathlib import Path

from snapshot import Bill, Run, seconds, snapshot, utc

ROOT = Path(__file__).resolve().parent


def stage(db, bills, runs, *, previous=False):
    prefix = "old_" if previous else ""
    db.execute(f"""CREATE TABLE {prefix}bills (
        line_id TEXT PRIMARY KEY, revision INTEGER, cluster TEXT, start_s INTEGER, end_s INTEGER
    )""")
    db.execute(f"""CREATE TABLE {prefix}runs (
        run_id TEXT PRIMARY KEY, revision INTEGER, cluster TEXT, start_s INTEGER,
        end_s INTEGER, team TEXT, weight INTEGER
    )""")
    db.executemany(f"INSERT INTO {prefix}bills VALUES (?,?,?,?,?)", (
        (b.line_id, b.revision, b.cluster, b.start_s, b.end_s) for b in bills.values()
    ))
    db.executemany(f"INSERT INTO {prefix}runs VALUES (?,?,?,?,?,?,?)", (
        (r.run_id, r.revision, r.cluster, r.start_s, r.end_s, r.team, r.weight) for r in runs.values()
    ))


def affected(previous, current) -> list[str]:
    with closing(sqlite3.connect(":memory:")) as db:
        stage(db, *previous, previous=True)
        stage(db, *current)
        query = (ROOT / "affected.sql").read_text(encoding="utf-8")
        return [key for key, in db.execute(query)]


def split(bills: dict[str, Bill], runs: dict[str, Run]) -> dict:
    """Use the same interval query locally and on a Spark SQL warehouse."""
    timeline = defaultdict(dict)
    with closing(sqlite3.connect(":memory:")) as db:
        stage(db, bills, runs)
        query = (ROOT / "segments.sql").read_text(encoding="utf-8")
        for key, start, end, team, weight in db.execute(query):
            timeline[key].setdefault((start, end), {})[team] = weight
    return timeline


def apportion(cents: int, service: dict[str, Fraction]) -> dict[str, int]:
    """Round once per invoice line. A credit must reverse a matching charge exactly."""
    total = sum(service.values())
    quotas = {team: Fraction(abs(cents) * duration, total) for team, duration in service.items()}
    units = {team: int(q) for team, q in quotas.items()}
    order = sorted(quotas, key=lambda team: (units[team] - quotas[team], team))
    for team in order[:abs(cents) - sum(units.values())]:
        units[team] += 1
    return {team: -units[team] if cents < 0 else units[team] for team in sorted(units)}


def allocate(bill: Bill, timeline: dict) -> dict:
    service = defaultdict(Fraction)
    cursor = bill.start_s
    segments = []
    for (start, end), weights in sorted(timeline.items()):
        if start != cursor or end <= start or not weights or min(weights.values()) <= 0:
            raise ValueError(f"{bill.line_id}: gap, overlap or invalid weights at {cursor}")
        duration = Fraction(end - start, sum(weights.values()))
        for team, weight in weights.items():
            service[team] += duration * weight
        cursor = end
        segments.append({"start": utc(start), "end": utc(end), "weights": weights})
    if cursor != bill.end_s or sum(service.values()) != bill.end_s - bill.start_s:
        raise ValueError(f"{bill.line_id}: occupancy does not cover the billing interval")
    return {
        "line_id": bill.line_id, "revision": bill.revision, "currency": bill.currency,
        "amount_cents": bill.amount_cents, "cluster": bill.cluster, "segments": segments,
        "shares": apportion(bill.amount_cents, service),
    }


def reconcile(bills: dict[str, Bill], lines: list[dict]) -> dict:
    """Reject missing, duplicate, mispriced or out-of-balance lines before publication."""
    if Counter(line["line_id"] for line in lines) != Counter(bills.keys()):
        raise ValueError("line identities do not match the source snapshot")
    totals = defaultdict(Counter)
    source = Counter()
    for bill in bills.values():
        source[bill.currency] += bill.amount_cents
    for line in lines:
        bill = bills[line["line_id"]]
        values = line["shares"].values()
        if (line["currency"] != bill.currency or line["revision"] != bill.revision
                or line["amount_cents"] != bill.amount_cents
                or not values or sum(values) != bill.amount_cents
                or any(type(n) is not int or n * bill.amount_cents < 0 for n in values)
                or (bill.amount_cents == 0 and any(values))):
            raise ValueError(f"{bill.line_id}: line failed reconciliation")
        # Counter addition discards negative counts. update keeps credits intact.
        totals[bill.currency].update(line["shares"])
    result = {}
    for currency, teams in sorted(totals.items()):
        delta = sum(teams.values()) - source[currency]
        if delta:
            raise ValueError(f"{currency}: difference of {delta} cents")
        result[currency] = {
            "amount_cents": source[currency], "shares": dict(sorted(teams.items())), "delta_cents": delta
        }
    return result


def report(folder: Path, cutoff: int | None = None, since: int | None = None) -> dict:
    if cutoff is not None and since is not None and cutoff < since:
        raise ValueError("the baseline cannot be later than the report")
    bills, runs = snapshot(folder, cutoff)
    timeline = split(bills, runs)
    lines = [allocate(bills[key], timeline[key]) for key in sorted(bills)]
    data = {
        "as_of": utc(cutoff) if cutoff is not None else None,
        "lines": lines,
        "currencies": reconcile(bills, lines),
    }
    if since is not None:
        data["baseline"] = utc(since)
        data["affected_lines"] = affected(snapshot(folder, since, allow_empty=True), (bills, runs))
    return data


def money(n: int) -> str:
    return f"{'-' if n < 0 else ''}{abs(n) // 100}.{abs(n) % 100:02d}"


def show(data: dict) -> None:
    if "affected_lines" in data:
        print("Replay scope   " + (", ".join(data["affected_lines"]) or "no changes"))
    for line in data["lines"]:
        shares = "   ".join(f"{team} {money(n)}" for team, n in line["shares"].items())
        print(f"{line['line_id']} v{line['revision']}   {line['currency']} "
              f"{money(line['amount_cents']):>8}   {shares}")
    for code, totals in data["currencies"].items():
        print(f"{code}   invoiced {money(totals['amount_cents'])}   "
              f"allocated {money(sum(totals['shares'].values()))}   "
              f"difference {money(totals['delta_cents'])}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / "examples", help="folder of input CSVs")
    parser.add_argument("--as-of", type=seconds, metavar="YYYY-MM-DDTHH:MM:SSZ",
                        help="include revisions published at or before this timestamp")
    parser.add_argument("--changed-since", type=seconds, metavar="YYYY-MM-DDTHH:MM:SSZ",
                        help="also list affected lines since a published snapshot")
    parser.add_argument("--json", action="store_true", help="include the full allocation trail")
    args = parser.parse_args()
    try:
        result = report(args.input, args.as_of, args.changed_since)
    except (ValueError, OSError, csv.Error, sqlite3.Error) as error:
        parser.error(str(error))
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        show(result)
