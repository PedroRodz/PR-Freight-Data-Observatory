"""
Sea lanes: the modeled routes are complete and connected, and the numbers drawn on them add up
to the maritime trade they come from.
"""

import unittest
from collections import defaultdict

from app.dao.lanes_dao import LanesDAO
from app.filters import apply_filters, parse_filters
from app.handler.freight import FreightHandler
from app.store import get_sea_lanes, get_store


def maritime_by_route(f):
    out = defaultdict(int)
    for fl in apply_filters(get_store()["flows"], f):
        if fl["mode"] == "maritime":
            out[f"{fl['partner_id']}|{fl['port_id']}"] += fl["value_usd"]
    return out


class SeaLaneDataTests(unittest.TestCase):

    def setUp(self):
        self.lanes = get_sea_lanes()
        self.store = get_store()

    def test_every_mapped_maritime_partner_has_a_route(self):
        missing = set()
        for fl in self.store["flows"]:
            if fl["mode"] != "maritime":
                continue
            if self.store["partners"][fl["partner_id"]]["lat"] is None:
                continue       # e.g. U.S. mainland 'district not given': not on the map at all
            if f"{fl['partner_id']}|{fl['port_id']}" not in self.lanes["routes"]:
                missing.add(f"{fl['partner_id']}|{fl['port_id']}")
        self.assertEqual(missing, set())

    def test_routes_are_continuous_lines(self):
        """Consecutive segments of a route must touch (allowing for the ±360° date-line shift)."""
        def touch(a, b):
            return abs(a[1] - b[1]) < 1e-6 and min(abs(a[0] - b[0] + k) for k in (-360, 0, 360)) < 1e-6

        segs = self.lanes["segments"]
        for key, ids in self.lanes["routes"].items():
            for a, b in zip(ids, ids[1:]):
                ca, cb = segs[a]["coords"], segs[b]["coords"]
                ok = any(touch(p, q) for p in (ca[0], ca[-1]) for q in (cb[0], cb[-1]))
                self.assertTrue(ok, f"{key}: segments {a} and {b} do not touch")

    def test_routes_start_at_departure_and_end_at_the_pr_port(self):
        segs, ports = self.lanes["segments"], self.store["ports"]
        for key in ("CN|PR-SJU-SEA", "ES|PR-PON", "US-18|PR-ALL"):
            pid, port_id = key.split("|")
            ids = self.lanes["routes"][key]
            first, last = segs[ids[0]]["coords"], segs[ids[-1]]["coords"]
            start = self.lanes["starts"][pid]
            self.assertIn([start["lon"], start["lat"]], (first[0], first[-1]))
            end_port = ports["PR-SJU-SEA" if port_id == "PR-ALL" else port_id]
            self.assertIn([round(end_port["lon"], 4), round(end_port["lat"], 4)], (last[0], last[-1]))

    def test_main_partners_use_their_main_port(self):
        self.assertEqual(self.lanes["starts"]["US-18"]["port"], "Jacksonville")
        self.assertEqual(self.lanes["starts"]["CN"]["port"], "Shanghai")
        self.assertTrue(self.lanes["starts"]["CH"]["via_other_country"])   # landlocked: Rotterdam


class SeaLaneApiTests(unittest.TestCase):

    def test_segment_totals_add_up(self):
        f = parse_filters(start="2025-01", end="2025-12")
        res = LanesDAO().map_lanes(f)
        routes = maritime_by_route(f)
        lanes = get_sea_lanes()
        for ft in res["features"][-5:] + res["features"][:5]:       # the biggest and the smallest
            sid = ft["properties"]["segment_id"]
            expected = sum(routes[k] for k in lanes["routes_by_segment"][sid] if k in routes)
            self.assertEqual(ft["properties"]["value_usd"], expected)

    def test_all_maritime_value_is_drawn_or_reported(self):
        f = parse_filters(start="2025-01", end="2025-12")
        res = LanesDAO().map_lanes(f)
        total = sum(fl["value_usd"] for fl in apply_filters(get_store()["flows"], f) if fl["mode"] == "maritime")
        self.assertEqual(res["totals"]["value_usd"] + res["not_drawn"]["unrouted_value_usd"], total)

    def test_segment_detail_matches_the_map(self):
        f = parse_filters(scope="international")
        dao = LanesDAO()
        res = dao.map_lanes(f)
        trunk = res["features"][-1]["properties"]                    # the busiest segment
        detail = dao.lane_segment(f, trunk["segment_id"])
        self.assertEqual(detail["totals"]["value_usd"], trunk["value_usd"])
        self.assertEqual(len(detail["partners"]), trunk["partners"])
        self.assertEqual(sum(p["value_usd"] for p in detail["partners"]), trunk["value_usd"])
        self.assertAlmostEqual(sum(p["share_pct"] for p in detail["partners"]), 100, delta=0.5)

    def test_partner_filter_draws_only_its_route(self):
        f = parse_filters(partner="CN", scope="international")
        res = LanesDAO().map_lanes(f)
        self.assertEqual(set(res["partner_segments"]), {"CN"})
        self.assertTrue(all(ft["properties"]["partners"] == 1 for ft in res["features"]))

    def test_without_maritime_nothing_is_drawn(self):
        res = LanesDAO().map_lanes(parse_filters(modes="aerial"))
        self.assertFalse(res["maritime_selected"])
        self.assertEqual(res["features"], [])
        self.assertGreater(res["not_drawn"]["non_maritime_value_usd"], 0)

    def test_unknown_segment_is_404(self):
        from fastapi import HTTPException
        with self.assertRaises(HTTPException) as ctx:
            FreightHandler().lane_segment(999999)
        self.assertEqual(ctx.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
