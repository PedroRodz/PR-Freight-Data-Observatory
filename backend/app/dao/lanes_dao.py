"""
lanes_dao.py — the "sea lanes" map view: maritime trade drawn along modeled sea routes, so
routes that go the same way merge into shared segments instead of crossing each other.

MODELED: the Census data says which partner and which Puerto Rico port, never which route a
ship took. Each partner's route is the shortest path on a shared sea-lane network (see
scripts/build_sea_lanes.py). Only maritime trade is drawn; air and 'other' value is reported
in `not_drawn` so the map can say what it is leaving out.

The trade totals come from the backend (SQL GROUP BY partner, port, mode and direction in
PostgreSQL); the route geometry is reference data built offline into data/reference/sea_lanes.json.
"""

from collections import defaultdict

from app.dao.backends import get_backend
from app.store import get_sea_lanes


def _totals():
    return {"value_usd": 0, "weight_t": 0.0, "import_value_usd": 0, "export_value_usd": 0, "flows_missing_weight": 0}


def _add(t, g):
    """Add one group row (grouped by partner, port, mode and direction) to a running total."""
    t["value_usd"] += g["value_usd"]
    t["weight_t"] += g["weight_t"]
    t[f"{g['direction']}_value_usd"] += g["value_usd"]
    t["flows_missing_weight"] += g["missing_weight"]


def _out(t):
    return {**t, "weight_t": round(t["weight_t"], 1)}


class LanesDAO:

    def __init__(self, backend=None):
        self.backend = backend or get_backend()
        self.store = self.backend.reference()
        self.lanes = get_sea_lanes()

    def _route_totals(self, f):
        """Maritime totals per (partner, port), plus what can't be drawn on the lanes."""
        per_route = defaultdict(_totals)
        not_drawn = {"non_maritime_value_usd": 0, "unrouted_value_usd": 0, "unrouted_partners": set()}
        for g in self.backend.grouped(f, ["partner_id", "port_id", "mode", "direction"]):
            if g["mode"] != "maritime":
                not_drawn["non_maritime_value_usd"] += g["value_usd"]
                continue
            key = f"{g['partner_id']}|{g['port_id']}"
            if key not in self.lanes["routes"]:
                not_drawn["unrouted_value_usd"] += g["value_usd"]
                not_drawn["unrouted_partners"].add(g["partner_id"])
                continue
            _add(per_route[key], g)
        not_drawn["unrouted_partners"] = sorted(not_drawn["unrouted_partners"])
        return per_route, not_drawn

    def _partner(self, pid):
        p = self.store["partners"][pid]
        return {"partner_id": pid, "name": p["name"], "partner_type": p["type"]}

    def map_lanes(self, f):
        per_route, not_drawn = self._route_totals(f)
        seg_totals = defaultdict(lambda: {**_totals(), "partners": set()})
        partner_totals = defaultdict(_totals)
        partner_segments = defaultdict(set)
        for key, t in per_route.items():
            pid = key.split("|")[0]
            for k, v in t.items():
                partner_totals[pid][k] += v
            for sid in self.lanes["routes"][key]:
                st = seg_totals[sid]
                for k, v in t.items():
                    st[k] += v
                st["partners"].add(pid)
                partner_segments[pid].add(sid)

        segments = []
        for sid, t in seg_totals.items():
            if t["value_usd"] <= 0 and t["weight_t"] <= 0:
                continue
            partners = t.pop("partners")
            segments.append({"type": "Feature", "id": sid,
                             "geometry": {"type": "LineString", "coordinates": self.lanes["segments"][sid]["coords"]},
                             "properties": {"segment_id": sid, **_out(t), "partners": len(partners)}})
        segments.sort(key=lambda ft: (ft["properties"]["value_usd"], ft["id"]))     # small first, so big trunks draw on top

        departures = []
        for pid, t in partner_totals.items():
            s = self.lanes["starts"][pid]
            departures.append({"type": "Feature", "id": pid,
                               "geometry": {"type": "Point", "coordinates": [s["lon"], s["lat"]]},
                               "properties": {**self._partner(pid), **_out(t), "departure_port": s["port"],
                                              "departure_locode": s["locode"],
                                              "via_other_country": s["via_other_country"]}})
        departures.sort(key=lambda ft: (-ft["properties"]["value_usd"], ft["id"]))

        return {
            "type": "FeatureCollection",
            "features": segments,
            "departures": {"type": "FeatureCollection", "features": departures},
            "partner_segments": {pid: sorted(ids) for pid, ids in partner_segments.items()},
            "totals": _out({k: sum(t[k] for t in partner_totals.values()) for k in _totals()}),
            "not_drawn": not_drawn,
            "maritime_selected": "maritime" in f.modes,
            "modeled": True,
            "method": self.lanes["meta"]["method"],
        }

    def lane_segment(self, f, segment_id):
        """Every partner whose modeled route passes through one segment, with what it carries."""
        if segment_id not in self.lanes["segments"]:
            return None
        per_route, _ = self._route_totals(f)
        rows = defaultdict(lambda: {**_totals(), "ports": set()})
        for key in self.lanes["routes_by_segment"].get(segment_id, []):
            if key not in per_route:
                continue
            pid, port_id = key.split("|")
            r = rows[pid]
            for k, v in per_route[key].items():
                r[k] += v
            r["ports"].add(self.store["ports"][port_id]["name"])
        total = _totals()
        for r in rows.values():
            for k in total:
                total[k] += r[k]
        out = []
        for pid, r in rows.items():
            s = self.lanes["starts"][pid]
            ports = sorted(r.pop("ports"))
            out.append({**self._partner(pid), **_out(r), "pr_ports": ports,
                        "share_pct": round(100 * r["value_usd"] / total["value_usd"], 1) if total["value_usd"] else None,
                        "departure_port": s["port"], "via_other_country": s["via_other_country"]})
        out.sort(key=lambda r: (-r["value_usd"], r["partner_id"]))
        return {"segment_id": segment_id, "filters": f.as_dict(), "totals": _out(total),
                "partners": out, "modeled": True}
