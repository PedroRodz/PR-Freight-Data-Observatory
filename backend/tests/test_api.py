"""
API-layer tests: filter validation, period logic, and arithmetic. Every KPI and comparison is
recomputed by hand from the flow records (Objectives 4 and 5: 'independently verified as
arithmetically correct').
"""

import unittest

from fastapi import HTTPException

from app.dao.freight_dao import FreightDAO
from app.filters import apply_filters, parse_filters, resolve_period
from app.store import get_store


class FilterTests(unittest.TestCase):

    def assert400(self, **q):
        with self.assertRaises(HTTPException) as ctx:
            parse_filters(**q, known_ports={"PR-PON": {}}, known_partners={"CO": {}, "US-18": {}})
        self.assertEqual(ctx.exception.status_code, 400)

    def test_bad_inputs_rejected_with_400(self):
        self.assert400(modes="boat")
        self.assert400(start="2025-13")
        self.assert400(start="2025-1")
        self.assert400(start="2025-01-01")
        self.assert400(start="2025-06", end="2025-01")
        self.assert400(direction="sideways")
        self.assert400(port_id="PR-XXX")
        self.assert400(partner="ZZ")
        self.assert400(scope="mars")

    def test_defaults_and_normalization(self):
        f = parse_filters(modes="aerial,maritime", partner="us-18", known_partners={"US-18": {}})
        self.assertEqual(f.modes, ("maritime", "aerial"))   # canonical order
        self.assertEqual(f.partner, "US-18")                 # upper-cased
        self.assertEqual(parse_filters().modes, ("maritime", "aerial", "other"))

    def test_previous_period(self):
        months = ["2023-01", "2025-12"]
        cov = {"international": {"start": "2023-01", "end": "2025-12"}}
        p = resolve_period(parse_filters(start="2025-01", end="2025-12"), months, cov)
        self.assertEqual((p["previous"]["start"], p["previous"]["end"]), ("2024-01", "2024-12"))
        self.assertTrue(p["previous_has_data"])
        p = resolve_period(parse_filters(start="2025-03", end="2025-05"), months, cov)
        self.assertEqual((p["previous"]["start"], p["previous"]["end"]), ("2024-12", "2025-02"))
        p = resolve_period(parse_filters(start="2023-01", end="2023-06"), months, cov)
        self.assertFalse(p["previous_has_data"])

    def test_no_comparison_when_a_source_does_not_cover_the_previous_period(self):
        months = ["2023-01", "2025-12"]
        cov = {"international": {"start": "2023-01", "end": "2025-12"}, "domestic": {"start": "2025-01", "end": "2025-12"}}
        both = resolve_period(parse_filters(start="2025-01", end="2025-12"), months, cov)
        self.assertFalse(both["previous_has_data"])                 # mainland 2024 is missing -> no fake growth
        self.assertEqual(both["previous_missing_scopes"], ["domestic"])
        foreign = resolve_period(parse_filters(scope="international", start="2025-01", end="2025-12"), months, cov)
        self.assertTrue(foreign["previous_has_data"])

    def test_port_or_partner_narrows_the_sources_checked(self):
        """Regression: picking one island port (or a foreign partner) with no scope used to check mainland
        coverage too, so the 2024 comparison was withheld although only foreign records can match."""
        months = ["2023-01", "2025-12"]
        cov = {"international": {"start": "2023-01", "end": "2025-12"}, "domestic": {"start": "2025-01", "end": "2025-12"}}
        for kw in ({"port_id": "PR-PON"}, {"partner": "es"}):
            p = resolve_period(parse_filters(start="2025-01", end="2025-12", **kw), months, cov)
            self.assertTrue(p["previous_has_data"], kw)
            self.assertEqual(p["previous_missing_scopes"], [])
        for kw in ({"port_id": "PR-ALL"}, {"partner": "US-18"}):          # mainland only: still no 2024
            p = resolve_period(parse_filters(start="2025-01", end="2025-12", **kw), months, cov)
            self.assertFalse(p["previous_has_data"], kw)
            self.assertEqual(p["previous_missing_scopes"], ["domestic"])
        res = FreightDAO().kpis(parse_filters(port_id="PR-PON", start="2025-01", end="2025-12"))
        self.assertTrue(res["period"]["previous_has_data"])             # end to end through the real store


class ArithmeticTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.dao = FreightDAO()
        cls.f = parse_filters(scope="international", start="2025-01", end="2025-12", modes="maritime,aerial")
        cls.rows = [x for x in get_store()["flows"] if x["scope"] == "international"
                    and "2025-01" <= x["period"] <= "2025-12" and x["mode"] in ("maritime", "aerial")]

    def test_kpis_recomputed_by_hand(self):
        k = {x["key"]: x["value"] for x in self.dao.kpis(self.f)["kpis"]}
        weighed = [r for r in self.rows if r["weight_t"] is not None]
        w = sum(r["weight_t"] for r in weighed)
        self.assertAlmostEqual(k["weight_t"], w, delta=0.1)
        self.assertEqual(k["value_usd"], sum(r["value_usd"] for r in self.rows))
        self.assertAlmostEqual(k["value_per_t"], sum(r["value_usd"] for r in weighed) / w, delta=0.01)
        self.assertEqual(k["partners"], len({r["country_iso"] for r in self.rows}))
        imp = sum(r["weight_t"] for r in weighed if r["direction"] == "import")
        self.assertAlmostEqual(k["import_share_pct"], 100 * imp / w, delta=0.1)
        sea = [r for r in weighed if r["mode"] == "maritime"]
        cont = sum(r["containerized_weight_t"] for r in sea) / sum(r["weight_t"] for r in sea)
        self.assertAlmostEqual(k["containerized_share_pct"], 100 * cont, delta=0.1)

    def test_kpis_compare_with_previous_year(self):
        res = self.dao.kpis(self.f)
        self.assertTrue(res["period"]["previous_has_data"])
        for k in res["kpis"]:
            self.assertIsNotNone(k["previous"], k["key"])

    def test_by_mode_adds_up_to_kpis(self):
        k = {x["key"]: x["value"] for x in self.dao.kpis(self.f)["kpis"]}
        rows = self.dao.by_mode(self.f)["rows"]
        self.assertEqual(sum(r["value_usd"] for r in rows), k["value_usd"])
        self.assertAlmostEqual(sum(r["weight_t"] or 0 for r in rows), k["weight_t"], delta=0.5)
        self.assertAlmostEqual(sum(r["value_share_pct"] for r in rows), 100, delta=0.2)

    def test_period_over_period_current_equals_by_mode(self):
        pop = {r["mode"]: r for r in self.dao.period_over_period(self.f)["rows"]}
        for r in self.dao.by_mode(self.f)["rows"]:
            self.assertEqual(pop[r["mode"]]["value_usd"]["current"], r["value_usd"])

    def test_rankings_add_up(self):
        total_value = sum(r["value_usd"] for r in self.rows)
        ports = self.dao.by_port(self.f, 50, "value_usd")
        self.assertEqual(sum(r["value_usd"] for r in ports["rows"]), total_value)
        countries = self.dao.by_partner(self.f, 50, "value_usd")
        top = countries["rows"]
        self.assertEqual(top, sorted(top, key=lambda r: -r["value_usd"]))
        for r in top:
            self.assertEqual(r["import_value_usd"] + r["export_value_usd"], r["value_usd"])

    def test_timeseries_adds_up(self):
        ts = self.dao.timeseries(self.f, "month", "value")["series"]
        self.assertEqual(len(ts), 12)
        self.assertAlmostEqual(sum(p["maritime"] + p["aerial"] for p in ts), sum(r["value_usd"] for r in self.rows), delta=12)

    def test_map_layers_add_up(self):
        total_value = sum(r["value_usd"] for r in self.rows)
        for layer in (self.dao.map_ports(self.f), self.dao.map_partners(self.f), self.dao.map_routes(self.f)):
            self.assertEqual(sum(ft["properties"]["value_usd"] for ft in layer["features"]), total_value)

    def test_all_trade_is_foreign_plus_mainland(self):
        f_all = parse_filters(start="2025-01", end="2025-12")
        k = {x["key"]: x["value"] for x in self.dao.kpis(f_all)["kpis"]}
        scopes = self.dao.by_scope(f_all)["rows"]
        self.assertEqual(sum(r["value_usd"] for r in scopes), k["value_usd"])
        self.assertAlmostEqual(sum(r["weight_t"] for r in scopes), k["weight_t"], delta=0.5)
        dom = parse_filters(scope="domestic", start="2025-01", end="2025-12")
        self.assertEqual({x["country_iso"] for x in apply_filters(get_store()["flows"], dom)}, {"US"})
        self.assertEqual(self.dao.kpis(dom)["kpis"][3]["value"], 1)         # the mainland is one partner

    def test_unmapped_value_is_reported_not_hidden(self):
        dom = parse_filters(scope="domestic", start="2025-01", end="2025-12")
        layer = self.dao.map_partners(dom)
        drawn = sum(ft["properties"]["value_usd"] for ft in layer["features"])
        total = sum(x["value_usd"] for x in apply_filters(get_store()["flows"], dom))
        self.assertGreater(layer["unmapped_value_usd"], 0)
        self.assertEqual(drawn + layer["unmapped_value_usd"], total)

    def test_flow_table_paging_and_sorting(self):
        f = parse_filters(start="2025-01", end="2025-12")
        p1 = self.dao.flows(f, 10, 0, "-weight_t")
        p2 = self.dao.flows(f, 10, 10, "-weight_t")
        self.assertGreaterEqual(p1["items"][-1]["weight_t"], p2["items"][0]["weight_t"])
        last = self.dao.flows(f, 1, p1["total"] - 1, "-weight_t")["items"][0]
        self.assertIsNone(last["weight_t"])               # unknown weights go last


if __name__ == "__main__":
    unittest.main()
