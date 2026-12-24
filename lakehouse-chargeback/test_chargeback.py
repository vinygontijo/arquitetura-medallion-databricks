"""Compare boundary-based SQL to a slow, independent second-by-second model."""

import random
import tempfile
import unittest
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path

from chargeback import ROOT, affected, allocate, apportion, reconcile, report, split
from snapshot import Bill, Run, integer, seconds, snapshot

EXAMPLE = ROOT / "examples"


class BillingTests(unittest.TestCase):
    def test_first_run_includes_every_line(self):
        before_first_invoice = seconds("2026-06-01T00:00:00Z")
        current = report(EXAMPLE, since=before_first_invoice)
        self.assertEqual(current["affected_lines"], ["compute-42", "compute-73", "credit-42"])
        with self.assertRaisesRegex(ValueError, "no published invoice lines"):
            report(EXAMPLE, cutoff=before_first_invoice)

    def test_csv_integers_share_the_spark_long_range(self):
        for value in (-(2**63), 2**63 - 1):
            self.assertEqual(integer(str(value)), value)
        for value in (-(2**63) - 1, 2**63):
            with self.assertRaisesRegex(ValueError, "signed 64-bit"):
                integer(str(value))

    def test_corrected_invoice_with_scoped_credit(self):
        data = report(EXAMPLE)
        line = {x["line_id"]: x for x in data["lines"]}
        self.assertEqual(line["compute-42"]["shares"],
                         {"idle": 2000, "risk": 3500, "treasury": 6001, "untagged": 500})
        self.assertEqual(line["credit-42"]["shares"], {"risk": -150, "treasury": -450})
        self.assertEqual(data["currencies"]["USD"]["amount_cents"], 11401)
        self.assertEqual(data["currencies"]["BRL"]["shares"], {"cards": 2751, "risk": 2750})
        for group in data["currencies"].values():
            self.assertEqual(group["delta_cents"], 0)

    def test_replay_publication_cutoff_inclusive(self):
        cutoff = seconds("2026-06-04T08:00:00Z")
        self.assertEqual(report(EXAMPLE, cutoff - 1)["currencies"]["USD"]["amount_cents"], 14401)
        current = report(EXAMPLE, cutoff)["currencies"]
        self.assertEqual(current["USD"]["amount_cents"], 11401)
        self.assertIn("untagged", current["BRL"]["shares"])
        self.assertNotIn("untagged", report(EXAMPLE, cutoff + 3600)["currencies"]["BRL"]["shares"])

    def test_reordering_and_duplicate_delivery_do_not_change_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            for path in EXAMPLE.glob("*.csv"):
                header, *rows = path.read_text().splitlines()
                (Path(tmp) / path.name).write_text("\n".join([header, *reversed(rows), *rows]))
            self.assertEqual(report(Path(tmp)), report(EXAMPLE))

    def test_rejects_ambiguous_revisions_bad_values_and_reserved_team_names(self):
        cases = [
            ("charges", "15001", "15002", "conflicting revision"),
            ("charges", "15001", "150.01", "integer"),
            ("charges", "15001", str(2**63), "signed 64-bit"),
            ("runs", "score-cards,1,", f"score-cards,{2**63},", "signed 64-bit"),
            ("charges", "10:00:00", "09:00:00", "interval"),
            ("charges", "USD", "EUR", "currencies"),
            ("runs", "risk", "idle", "team"),
            ("runs", "risk,1", "risk,0", "weight"),
            ("runs", "09:42:00Z", "09:42:00", "UTC"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for feed, old, new, reason in cases:
                with self.subTest(failure=reason):
                    for path in EXAMPLE.glob("*.csv"):
                        body = path.read_text()
                        if path.stem == feed:
                            duplicate = body.splitlines()[1].replace(old, new)
                            body += duplicate + "\n"
                        (Path(tmp) / path.name).write_text(body)
                    with self.assertRaisesRegex(ValueError, reason):
                        report(Path(tmp))

    def test_offsets_cannot_hide_broken_lines(self):
        bills, _ = snapshot(EXAMPLE)
        lines = report(EXAMPLE)["lines"]
        for line in lines:
            if line["currency"] == "USD":
                line["shares"]["risk"] += 1 if line["line_id"] == "compute-42" else -1
        with self.assertRaisesRegex(ValueError, "line failed"):
            reconcile(bills, lines)
        with self.assertRaisesRegex(ValueError, "identities"):
            reconcile(bills, lines + lines[:1])

    def test_boundary_contact_and_unrelated_clusters_are_idle(self):
        bill = Bill("b", 1, "a", 10, 15, "BRL", -25)
        runs = [
            Run("left", 1, "a", 5, 10, "cards", 1),
            Run("right", 1, "a", 15, 20, "cards", 1),
            Run("elsewhere", 1, "b", 10, 15, "risk", 3),
        ]
        intervals = split({"b": bill}, {r.run_id: r for r in runs})
        self.assertEqual(allocate(bill, intervals["b"])["shares"], {"idle": -25})

    def test_split_runs_cannot_win_extra_cents(self):
        bill = Bill("b", 1, "a", 0, 2, "USD", 2)
        equal = {"cards": 1, "risk": 1}
        whole = allocate(bill, {(0, 2): equal})
        split_run = allocate(bill, {(0, 1): equal, (1, 2): equal})
        self.assertEqual(whole["shares"], split_run["shares"])
        self.assertEqual(split_run["shares"], {"cards": 1, "risk": 1})
        with self.assertRaisesRegex(ValueError, "gap"):
            allocate(bill, {(1, 2): equal})

    def test_tie_reversal_and_integer_precision(self):
        equal = {"z": Fraction(1, 3), "a": Fraction(1, 3)}
        self.assertEqual(apportion(1, equal), {"a": 1, "z": 0})
        for cents in (0, 3, 2**60 + 1):
            shares = apportion(cents, equal)
            self.assertEqual(sum(shares.values()), cents)
            self.assertEqual(shares["a"], (cents + 1) // 2)
            self.assertEqual(apportion(-cents, equal), {k: -v for k, v in shares.items()})

    def test_replacing_only_affected_lines_matches_full_replay(self):
        since = seconds("2026-06-03T23:59:59Z")
        before = report(EXAMPLE, since)
        after = report(EXAMPLE, since=since)
        self.assertEqual(after["affected_lines"], ["compute-42", "compute-73"])
        staged = {line["line_id"]: line for line in before["lines"]}
        for line in after["lines"]:
            if line["line_id"] in after["affected_lines"]:
                staged[line["line_id"]] = line
        self.assertEqual(list(staged.values()), after["lines"])
        self.assertEqual(report(EXAMPLE, since, since)["affected_lines"], [])

    def test_moved_run_invalidates_both_clusters(self):
        bills = {k: Bill(k, 1, k, 1, 8, "USD", 3) for k in ("a", "b", "c")}
        bills["later"] = Bill("later", 1, "a", 8, 10, "USD", 4)
        old = {"task": Run("task", 1, "a", 3, 8, "cards", 1)}
        new = {"task": Run("task", 2, "b", 1, 4, "cards", 1)}
        self.assertEqual(affected((bills, old), (bills, new)), ["a", "b"])

    def test_random_schedules_against_discrete_oracle(self):
        rng = random.Random(812)
        for case in range(200):
            end = rng.randint(1, 30)
            bill = Bill("bill", 1, "a", 0, end, "USD", rng.randint(-5000, 5000))
            runs = {}
            for i in range(rng.randrange(12)):
                start = rng.randint(-10, end)
                team = rng.choice(["risk", "treasury", "cards", "untagged"])
                runs[str(i)] = Run(str(i), 1, "a", start, start + rng.randint(1, 40),
                                   team, rng.randint(1, 6))
            timeline = split({"bill": bill}, runs)["bill"]
            exact = defaultdict(Fraction)
            for t in range(end):
                active = Counter()
                for job in runs.values():
                    if job.start_s <= t < job.end_s:
                        active[job.team] += job.weight
                active = active or {"idle": 1}
                observed = [v for (lo, hi), v in timeline.items() if lo <= t < hi]
                self.assertEqual(observed, [active], f"case {case}, second {t}")
                for team, weight in active.items():
                    exact[team] += Fraction(weight, sum(active.values()))
            shares = allocate(bill, timeline)["shares"]
            self.assertEqual(shares, apportion(bill.amount_cents, exact))
            self.assertEqual(sum(shares.values()), bill.amount_cents)
            for team, seconds_used in exact.items():
                quota = seconds_used * bill.amount_cents / end
                self.assertLess(abs(shares[team] - quota), 1)


if __name__ == "__main__":
    unittest.main()
