"""
Smart agent tests. Two kinds, as with the rest of the suite:

1. HAND-MADE flows: tiny data where every number in every sentence can be computed by hand,
   including the rules that must NOT report something (minimum volume, thresholds).
2. REAL DATA: the findings for the real Census data are recomputed straight from the flow records
   and must match the numbers the agent put in its sentences.
"""

import unittest

from app import insights
from app.dao.insights_dao import InsightsDAO
from app.filters import apply_filters, parse_filters
from app.store import get_store

NAMES = {"AA": "Alpha", "BB": "Beta", "CC": "Gamma", "DD": "Delta", "EE": "Echo"}


def flow(iso, value, period="2025-03", mode="maritime", direction="import", port="PR-X", weight=100.0):
    return {"scope": "international", "direction": direction, "period": period, "port_id": port,
            "country_iso": iso, "partner_id": iso, "mode": mode, "weight_t": weight, "value_usd": value,
            "containerized_weight_t": None, "containerized_value_usd": None}


def run(now, before, **kw):
    kw.setdefault("start", "2025-03")
    kw.setdefault("end", "2025-03")
    kw.setdefault("months_now", ["2025-03"])
    return insights.analyze(now, before, partner_name=lambda i: NAMES.get(i, i), port_name=lambda p: p, **kw)


def kinds(result):
    return [f["kind"] for f in result["findings"]]


class SentenceTests(unittest.TestCase):

    def test_headline_numbers_and_wording(self):
        now = [flow("AA", 120_000_000, weight=60.0)]
        before = [flow("AA", 100_000_000, period="2024-03", weight=50.0)]
        head = run(now, before)["findings"][0]
        self.assertEqual(head["kind"], "headline")
        self.assertEqual(head["evidence"]["value_change_pct"], 20.0)
        self.assertEqual(head["evidence"]["weight_change_pct"], 20.0)
        self.assertIn("$120.0 million", head["text"])
        self.assertIn("up 20.0% from $100.0 million", head["text"])
        self.assertIn("Mar 2025", head["text"])
        self.assertIn("Mar 2024", head["text"])

    def test_decrease_is_worded_as_down(self):
        head = run([flow("AA", 80_000_000)], [flow("AA", 100_000_000, period="2024-03")])["findings"][0]
        self.assertIn("down 20.0%", head["text"])

    def test_money_formatting(self):
        self.assertEqual(insights.fmt_usd(2_340_000_000), "$2.3 billion")
        self.assertEqual(insights.fmt_usd(45_600_000), "$45.6 million")
        self.assertEqual(insights.fmt_usd(12_345), "$12,345")


class MinimumVolumeAndRankingTests(unittest.TestCase):

    def setUp(self):
        # earlier period: Beta 100M, Gamma 10M, Delta 1M (below the 5M floor); total 111M
        self.before = [flow("BB", 100_000_000, period="2024-03"), flow("CC", 10_000_000, period="2024-03"),
                       flow("DD", 1_000_000, period="2024-03")]
        # now: Beta 150M (+50M, +50%), Gamma 40M (+30M, +300%), Delta 50M (+4900%, but tiny before)
        self.now = [flow("BB", 150_000_000), flow("CC", 40_000_000), flow("DD", 50_000_000)]

    def test_a_partner_too_small_before_is_not_reported_as_a_mover(self):
        r = run(self.now, self.before)
        movers = [f["evidence"]["id"] for f in r["findings"] if f["kind"] == "partner_gainer"]
        self.assertNotIn("DD", movers)
        self.assertTrue(any("too small" in n and n.startswith("1 partners") for n in r["notes"]))

    def test_movers_are_ranked_by_dollars_not_by_percent(self):
        r = run(self.now, self.before)
        movers = [f["evidence"]["id"] for f in r["findings"] if f["kind"] == "partner_gainer"]
        self.assertEqual(movers, ["BB", "CC"])             # +50M ranks above +30M although +300% > +50%

    def test_mover_sentence_matches_its_evidence(self):
        r = run(self.now, self.before)
        bb = next(f for f in r["findings"] if f["kind"] == "partner_gainer" and f["evidence"]["id"] == "BB")
        self.assertEqual(bb["evidence"]["change_usd"], 50_000_000)
        self.assertEqual(bb["evidence"]["change_pct"], 50.0)
        self.assertEqual(bb["text"], "Trade with Beta grew $50.0 million (up 50.0%), from $100.0 million to $150.0 million.")

    def test_small_changes_are_not_reported(self):
        before = [flow("BB", 100_000_000, period="2024-03"), flow("CC", 100_000_000, period="2024-03")]
        now = [flow("BB", 105_000_000), flow("CC", 98_000_000)]         # +5% and -2%: under the 10% rule
        self.assertFalse([k for k in kinds(run(now, before)) if "gainer" in k or "decliner" in k])

    def test_a_partner_that_stopped_is_worded_as_no_trade(self):
        before = [flow("BB", 100_000_000, period="2024-03"), flow("CC", 100_000_000, period="2024-03")]
        r = run([flow("BB", 100_000_000)], before)
        cc = next(f for f in r["findings"] if f["kind"] == "partner_decliner")
        self.assertEqual(cc["text"], "No trade with Gamma was recorded in the selected months, down from $100.0 million a year earlier.")


class ModeShiftTests(unittest.TestCase):

    def test_reported_when_air_share_moves_enough(self):
        before = [flow("AA", 50, period="2024-03"), flow("AA", 50, period="2024-03", mode="aerial")]   # 50% air
        now = [flow("AA", 40), flow("AA", 60, mode="aerial")]                                           # 60% air
        f = next(f for f in run(now, before)["findings"] if f["kind"] == "mode_shift")
        self.assertEqual(f["evidence"]["shift_pts"], 10.0)
        self.assertEqual(f["text"], "Air's share of trade value rose from 50.0% to 60.0% (10.0 percentage points).")

    def test_not_reported_for_a_small_shift(self):
        before = [flow("AA", 50, period="2024-03"), flow("AA", 50, period="2024-03", mode="aerial")]
        now = [flow("AA", 49), flow("AA", 51, mode="aerial")]                                           # +1 point
        self.assertNotIn("mode_shift", kinds(run(now, before)))


class OtherFindingsTests(unittest.TestCase):

    def test_no_comparison_available_is_said_plainly(self):
        r = run([flow("AA", 10)], None, comparison_note="No data exists for the same months a year earlier.")
        self.assertNotIn("headline", kinds(r))
        self.assertIn("No data exists for the same months a year earlier.", r["notes"])

    def test_empty_selection(self):
        r = run([], None)
        self.assertEqual(r["findings"], [])
        self.assertIn("nothing to analyze", r["notes"][0])

    def test_seasonality_needs_a_full_year(self):
        months = [f"2025-{m:02d}" for m in range(1, 13)]
        flat = [flow("AA", 100, period=m) for m in months]
        self.assertNotIn("seasonality", kinds(run(flat, None, start="2025-01", end="2025-12", months_now=months)))
        spiky = [flow("AA", 100, period=m) for m in months[:-1]] + [flow("AA", 400, period="2025-12")]
        f = next(f for f in run(spiky, None, start="2025-01", end="2025-12", months_now=months)["findings"] if f["kind"] == "seasonality")
        self.assertEqual(f["evidence"]["peak_month"], "2025-12")
        self.assertEqual(f["evidence"]["low_month"], "2025-01")
        self.assertIn("December 2025", f["text"])
        self.assertNotIn("seasonality", kinds(run(spiky[:3], None, months_now=months[:3])))      # under 12 months

    def test_concentration_share(self):
        now = [flow(i, v) for i, v in (("AA", 50), ("BB", 20), ("CC", 10), ("DD", 10), ("EE", 5), ("FF", 5))]
        f = next(f for f in run(now, None)["findings"] if f["kind"] == "concentration")
        self.assertEqual(f["evidence"]["top5_share_pct"], 95.0)      # (50+20+10+10+5) of 100


class PartnerGroupTests(unittest.TestCase):
    """k-means on partner profiles: 10 clearly air-heavy high-value partners and 10 clearly sea-heavy ones."""

    @staticmethod
    def two_blocs():
        flows = []
        for i in range(10):
            iso = f"A{i}"          # air-heavy, exports, expensive per tonne, small weight
            flows += [flow(iso, 900_000_000 + i * 1_000_000, mode="aerial", direction="export", weight=100.0 + i),
                      flow(iso, 50_000_000, mode="maritime", direction="export", weight=5_000.0)]
        for i in range(10):
            iso = f"S{i}"          # sea-heavy, imports, cheap per tonne, large weight
            flows += [flow(iso, 40_000_000 + i * 100_000, mode="maritime", direction="import", weight=900_000.0 + i),
                      flow(iso, 1_000_000, mode="aerial", direction="import", weight=10.0)]
        return flows

    def test_two_clear_groups_are_found_and_described(self):
        finding, status = insights.partner_groups(self.two_blocs(), lambda i: i)
        self.assertEqual(status, "ok")
        ev = finding["evidence"]
        self.assertEqual(ev["k"], 2)
        self.assertGreaterEqual(ev["silhouette"], insights.MIN_SILHOUETTE)
        self.assertEqual(sorted(g["partners"] for g in ev["groups"]), [10, 10])
        modes = {g["mode_mix"] for g in ev["groups"]}
        self.assertEqual(modes, {"mostly air", "mostly sea"})
        for g in ev["groups"]:                                              # each group is pure
            self.assertEqual(len({m[0] for m in g["members"]}), 1)
        self.assertAlmostEqual(sum(g["value_share_pct"] for g in ev["groups"]), 100.0, delta=0.2)

    def test_same_input_gives_identical_groups(self):
        a, _ = insights.partner_groups(self.two_blocs(), lambda i: i)
        b, _ = insights.partner_groups(self.two_blocs(), lambda i: i)
        self.assertEqual(a, b)

    def test_too_few_partners_gives_no_groups_and_says_why(self):
        few = [flow(f"P{i}", 1_000_000 * (i + 1)) for i in range(5)]
        finding, status = insights.partner_groups(few, lambda i: i)
        self.assertIsNone(finding)
        self.assertIn("too few partners (5)", status)

    def test_partners_without_weight_are_left_out_of_the_profiles(self):
        rows = insights.partner_profiles([flow("AA", 100, weight=None), flow("BB", 100)], lambda i: i)
        self.assertEqual([r["id"] for r in rows], ["BB"])


class RealDataTests(unittest.TestCase):
    """The agent's numbers for the real data equal what the flow records say."""

    @classmethod
    def setUpClass(cls):
        cls.store = get_store()
        cls.f = parse_filters(start="2025-01", end="2025-12", scope="international")
        cls.res = InsightsDAO().insights(cls.f)

    def test_headline_equals_the_sums_of_the_flow_records(self):
        now = apply_filters(self.store["flows"], self.f)
        before = apply_filters(self.store["flows"], self.f, "2024-01", "2024-12")
        head = next(x for x in self.res["findings"] if x["kind"] == "headline")["evidence"]
        self.assertEqual(head["value_usd"], sum(x["value_usd"] for x in now))
        self.assertEqual(head["value_usd_before"], sum(x["value_usd"] for x in before))

    def test_every_partner_mover_matches_its_own_flows(self):
        for fnd in self.res["findings"]:
            if fnd["kind"] not in ("partner_gainer", "partner_decliner"):
                continue
            iso = fnd["evidence"]["id"]
            cur = sum(x["value_usd"] for x in apply_filters(self.store["flows"], self.f) if x["country_iso"] == iso)
            prev = sum(x["value_usd"] for x in apply_filters(self.store["flows"], self.f, "2024-01", "2024-12") if x["country_iso"] == iso)
            self.assertEqual((fnd["evidence"]["value_usd"], fnd["evidence"]["value_usd_before"]), (cur, prev))
            self.assertGreaterEqual(prev, insights.MIN_PREVIOUS_VALUE_USD)

    def test_both_sources_have_a_prior_year_so_everything_is_compared(self):
        """The mainland files now go back to 2023, so a 2025 window compares foreign and mainland trade."""
        res = InsightsDAO().insights(parse_filters(start="2025-01", end="2025-12"))
        self.assertFalse(any("foreign trade only" in n for n in res["notes"]))
        self.assertTrue(res["findings"][0]["text"].startswith("Trade value in"))

    def test_when_mainland_has_no_prior_year_the_comparison_says_foreign_only(self):
        """The path for a source that starts later than the other (as the mainland data once did)."""
        from unittest import mock

        from app.dao import insights_dao
        real = insights_dao.get_backend()

        class LateMainland:
            def __getattr__(self, name):
                return getattr(real, name)

            def reference(self):
                ref = dict(real.reference())
                ref["coverage"] = {**ref["coverage"], "domestic": {"start": "2025-01", "end": "2025-12"}}
                return ref

        insights_dao._compute.cache_clear()
        try:
            with mock.patch.object(insights_dao, "get_backend", return_value=LateMainland()):
                res = InsightsDAO().insights(parse_filters(start="2025-01", end="2025-12"))
        finally:
            insights_dao._compute.cache_clear()
        self.assertTrue(any("foreign trade only" in n for n in res["notes"]))
        self.assertTrue(res["findings"][0]["text"].startswith("Foreign trade value in"))

    def test_no_comparison_when_the_year_before_is_not_covered(self):
        res = InsightsDAO().insights(parse_filters(start="2023-01", end="2023-06"))
        self.assertIsNone(res["period"]["compared_with"])
        self.assertNotIn("headline", [x["kind"] for x in res["findings"]])
        self.assertTrue(any("No data exists" in n for n in res["notes"]))

    def test_a_single_partner_skips_partner_comparisons_and_groups(self):
        res = InsightsDAO().insights(parse_filters(partner="CO", start="2025-01", end="2025-12"))
        self.assertTrue(res["groups_status"].startswith("not applicable"))
        self.assertFalse([x for x in res["findings"] if x["kind"].startswith("partner_")])

    def test_repeated_calls_give_the_same_answer(self):
        self.assertEqual(InsightsDAO().insights(self.f), InsightsDAO().insights(self.f))


if __name__ == "__main__":
    unittest.main()
