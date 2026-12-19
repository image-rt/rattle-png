"""Protect pairing, warm-up exclusion and the per-image target counts."""
from contextlib import redirect_stdout
from io import StringIO
import unittest

from measure_team import (
    AFFINITY, BALANCED, BUDGET, HISTORY, INPLACE, KEYS, LANES, MAJORITY, MEMORY,
    PHOTOS, STANDARD, binary, command,
)
from team_report import pool, summarize


def fixtures(matrix=STANDARD):
    names = sorted(PHOTOS)
    for mode, variants in matrix.items():
        for driver, n in variants:
            for j in range(int(mode == "cold"), len(names) + 1):
                name = names[j - 1]
                size = 101 if n == 8 else 100
                yield dict(mode=mode, driver=driver, threads=n, round=1, position=j, image=name,
                           width=768, height=512, channels=3, peak_kib=8192, base_kib=4096,
                           ns=(100_000 if n == 8 else 1_000_000) if j else 99_000_000,
                           bytes=size, input_sha256=name, output_sha256=f"{size}-{name}")


class Report(unittest.TestCase):
    def test_inclusive_targets_and_priming_exclusion(self):
        out = StringIO()
        with redirect_stdout(out):
            summarize(fixtures())
        line = "| stripes-wide | 8 | 0.100 | 0.100 | 10.00× | 10.00× | 8.00 | 101 | +1.00% | 24 | 24 | 8.000 | +1.000% |"
        self.assertEqual(out.getvalue().count(line), 2)

    def test_reuse_requires_matching_outputs_and_counts_priming_memory(self):
        rows = list(fixtures(MEMORY))
        frame = next(r for r in rows if r["driver"] == "recycle-compact" and not r["position"])
        frame["peak_kib"] = 9216
        out = StringIO()
        with redirect_stdout(out):
            summarize(rows)
        self.assertEqual(out.getvalue().count(" | 9.000 |"), 1)
        frame["output_sha256"] = "changed"
        with redirect_stdout(StringIO()), self.assertRaisesRegex(ValueError, "changed output"):
            summarize(rows)

    def test_balanced_requires_every_worker_count(self):
        rows = list(fixtures(BALANCED))
        with redirect_stdout(StringIO()):
            summarize(rows)
            with self.assertRaises(ValueError):
                summarize(r for r in rows if r["threads"] != 5)

    def test_single_photo_over_budget_in_small_aggregate(self):
        rows = list(fixtures(KEYS))
        for row in rows:
            if row["driver"] == "recycle-residual" and row["image"] == "kodim13":
                row["bytes"] = 102
        out = StringIO()
        with redirect_stdout(out):
            summarize(rows)
        self.assertEqual(out.getvalue().count(" | +0.08% | 23 | 0 | 8.000 | +2.000% |"), 2)

    def test_affinity_requires_every_mask_and_identical_output(self):
        rows = list(fixtures(AFFINITY))
        with redirect_stdout(StringIO()):
            summarize(rows)
            with self.assertRaises(ValueError):
                summarize(r for r in rows if r["mode"] != "cpu0-15")
            rows[-1]["output_sha256"] = "changed"
            with self.assertRaisesRegex(ValueError, "changed output"):
                summarize(rows)

    def test_pool_keeps_individual_rounds_and_detects_changed_bytes(self):
        first = list(fixtures(INPLACE))
        second = [dict(r, ns=9_000_000) for r in first]
        second.extend(dict(r, round=2) for r in first)
        out = StringIO()
        with redirect_stdout(out):
            summarize(pool([first, second]))
        self.assertIn("inplace (3 rounds)", out.getvalue())
        self.assertIn("| series-original | 1 | 1.000 | 9.000 |", out.getvalue())
        second[-1]["output_sha256"] = "different"
        with self.assertRaisesRegex(ValueError, "changed output"):
            summarize(pool([first, second]))
        with self.assertRaisesRegex(ValueError, "consecutive"):
            list(pool([first, [], second]))

    def test_inplace_must_match_out_of_place_bytes(self):
        rows = list(fixtures(INPLACE))
        for row in rows:
            if row["driver"] == "inplace-residual20":
                row["output_sha256"] = "different"
        with redirect_stdout(StringIO()), self.assertRaisesRegex(ValueError, "changed output"):
            summarize(rows)

    def test_lanes_keep_fixed_png_identity(self):
        rows = list(fixtures(LANES))
        for label, code in [("fixed", 0), ("eager", 1), ("selective", 2)]:
            self.assertEqual(command(binary("inplace-" + label)), ("stripes-lanes", (code,)))
        with redirect_stdout(StringIO()):
            for r in rows:
                if r["driver"] == "inplace-eager":
                    r["output_sha256"] = "different"
            summarize(rows)
            with self.assertRaisesRegex(ValueError, "changed output"):
                summarize(dict(r, bytes=99) if r["driver"] == "inplace-fixed" else r
                          for r in rows)

    def test_majority_requires_both_profiles(self):
        self.assertEqual(command(binary("inplace-majority4")), ("stripes-majority", (4096,)))
        rows = list(fixtures(MAJORITY))
        with redirect_stdout(StringIO()):
            summarize(rows)
            with self.assertRaises(ValueError):
                summarize(r for r in rows if r["driver"] != "inplace-history4")

    def test_history_uses_distinct_window_lengths(self):
        rows = list(fixtures(HISTORY))
        for k in (0, 4, 8, 16, 32):
            driver = f"inplace-history{k}"
            self.assertEqual(command(binary(driver)), ("stripes-history", (k * 1024,)))
            for r in rows:
                if r["driver"] == driver:
                    r["output_sha256"] = f"{k}-{r['image']}"
        with redirect_stdout(StringIO()):
            summarize(rows)
            with self.assertRaises(ValueError):
                summarize(r for r in rows if r["driver"] != "inplace-history0")

    def test_budget_pairs_specific_worker_counts(self):
        rows = list(fixtures(BUDGET))
        with redirect_stdout(StringIO()):
            summarize(rows)
            with self.assertRaises(ValueError):
                summarize(dict(r, threads=6) if r["driver"] == "recycle-compact" else r
                          for r in rows)

    def test_key_study_requires_fixed_short_control(self):
        rows = list(fixtures(KEYS))
        with redirect_stdout(StringIO()):
            summarize(rows)
            with self.assertRaises(ValueError):
                summarize(r for r in rows if r["driver"] != "recycle-short")

    def test_incomplete_or_duplicate(self):
        rows = list(fixtures())
        for bad in ([], rows[1:], rows[:-1], rows + rows[:1]):
            with redirect_stdout(StringIO()), self.assertRaises(ValueError):
                summarize(bad)

    def test_changed_input_output_order_and_timing(self):
        for key, value in (("ns", 0), ("image", "kodim04"), ("input_sha256", "x"),
                           ("output_sha256", "y"), ("bytes", 97), ("round", 3)):
            with self.subTest(key=key):
                rows = list(fixtures())
                rows[1][key] = value
                with redirect_stdout(StringIO()), self.assertRaises(ValueError):
                    summarize(rows)


if __name__ == "__main__":
    unittest.main()
