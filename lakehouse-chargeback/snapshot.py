"""Validate both feeds and select one published revision per business key."""

import csv
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def seconds(value: str) -> int:
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value):
        raise ValueError(f"expected a UTC timestamp with second precision, got {value!r}")
    instant = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    delta = instant - EPOCH
    return delta.days * 86400 + delta.seconds


def utc(s: int) -> str:
    return (EPOCH + timedelta(seconds=s)).isoformat().replace("+00:00", "Z")


def integer(value: str) -> int:
    if not re.fullmatch(r"-?[0-9]+", value):
        raise ValueError(f"expected an integer, got {value!r}")
    number = int(value)
    if not -(2**63) <= number < 2**63:
        raise ValueError("expected a signed 64-bit integer")
    return number


@dataclass(frozen=True)
class Bill:
    line_id: str
    revision: int
    cluster: str
    start_s: int
    end_s: int
    currency: str
    amount_cents: int


@dataclass(frozen=True)
class Run:
    run_id: str
    revision: int
    cluster: str
    start_s: int
    end_s: int
    team: str
    weight: int


def _parse(row: list[str], billing: bool) -> tuple[int, Bill | Run]:
    key, rev, published, cluster, start, end, label, qty = row
    if not key or not cluster or any(field != field.strip() for field in row):
        raise ValueError("supply an ID and cluster, without surrounding whitespace")
    version, first, last, value = integer(rev), seconds(start), seconds(end), integer(qty)
    if version < 1 or last <= first:
        raise ValueError("expected positive revision and nonempty interval")
    if billing:
        if label not in {"BRL", "USD"}:
            raise ValueError("supported currencies are BRL and USD")
        return seconds(published), Bill(key, version, cluster, first, last, label, value)
    if label and (label in {"idle", "untagged"} or not re.fullmatch("[a-z][a-z0-9_-]*", label)):
        raise ValueError("expected a lowercase team slug or blank, excluding idle and untagged")
    if not 1 <= value <= 1_000_000:
        raise ValueError("weight must be between 1 and 1000000")
    return seconds(published), Run(key, version, cluster, first, last, label or "untagged", value)


def _read(path: Path, cutoff: int | None, *, billing: bool) -> dict:
    key = "line_id" if billing else "run_id"
    labels = ["currency", "amount_cents"] if billing else ["team", "weight"]
    header = [key, "revision", "published_at", "cluster", "start", "end", *labels]
    versions, selected = {}, {}
    with path.open(encoding="utf-8", newline="") as source:
        reader = csv.reader(source, strict=True)
        if next(reader, None) != header:
            raise ValueError(f"{path}: expected columns {header}")
        for row in reader:
            try:
                published, item = _parse(row, billing)
                identity = row[0], item.revision
                if versions.setdefault(identity, (published, item)) != (published, item):
                    raise ValueError(f"conflicting revision {identity}")
                if cutoff is not None and published > cutoff:
                    continue
                if row[0] not in selected or item.revision > selected[row[0]].revision:
                    selected[row[0]] = item
            except ValueError as exc:
                raise ValueError(f"{path}:{reader.line_num}: {exc}") from exc
    return selected


def snapshot(
    folder: Path, cutoff: int | None = None, *, allow_empty: bool = False
) -> tuple[dict[str, Bill], dict[str, Run]]:
    bills = _read(folder / "charges.csv", cutoff, billing=True)
    runs = _read(folder / "runs.csv", cutoff, billing=False)
    if not bills and not allow_empty:
        raise ValueError("no published invoice lines at the selected cutoff")
    return bills, runs
