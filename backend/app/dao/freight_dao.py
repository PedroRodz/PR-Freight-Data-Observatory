"""
freight_dao.py — data access for every read endpoint.

The DAO never touches storage itself: it asks a backend (backends.py) for grouped sums of the
filtered flows, which PostgreSQL computes with GROUP BY and the memory backend in Python, and
turns them into the API's responses. So the numbers are the same whichever backend runs.
"""

from collections import defaultdict

from app.dao.aggregates import by_mode_rows, kpi_values, pct_change, period_key, total
from app.dao.backends import SORTABLE, get_backend  # noqa: F401  (SORTABLE is re-exported for the handler)
from app.filters import MODES, SCOPES, FlowFilters, resolve_period

KPI_META = [
    # key, label, unit, description (shown as a tooltip / screen-reader text)
    ("weight_t", "Freight weight", "t", "Total shipping weight in metric tonnes, sea and air. 'Other' value has no weight."),
    ("value_usd", "Trade value", "USD", "Value in US dollars, all transport methods."),
    ("value_per_t", "Value per tonne", "USD/t", "Value divided by weight, using only records that have a recorded weight."),
    ("partners", "Trading partners", "count", "Countries with recorded trade; the U.S. mainland counts as one."),
    ("import_share_pct", "Import share of weight", "%", "Imports ÷ (imports + exports), by weight, from Puerto Rico's point of view."),
    ("containerized_share_pct", "Containerized share", "%", "Share of foreign sea freight weight that moved in containers. Not reported for U.S. mainland trade."),
]

SCOPE_LABELS = {"international": "Foreign countries", "domestic": "U.S. mainland"}
ALL = FlowFilters(None, MODES, None, None, None, None, None)


def _r(x, nd=1):
    return round(x, nd)


def _sums():
    return {"weight_t": 0.0, "value_usd": 0, "import_weight_t": 0.0, "export_weight_t": 0.0}


def _add(a, g):
    """Add one group row (that has a `direction` key) to a running total."""
    a["weight_t"] += g["weight_t"]
    a["value_usd"] += g["value_usd"]
    a[f"{g['direction']}_weight_t"] += g["weight_t"]


def _rounded(a):
    return {"weight_t": _r(a["weight_t"]), "value_usd": a["value_usd"],
            "import_weight_t": _r(a["import_weight_t"]), "export_weight_t": _r(a["export_weight_t"])}


class FreightDAO:

    def __init__(self, backend=None):
        self.backend = backend or get_backend()
        self.store = self.backend.reference()     # ports, partners, months, coverage, report, flow_count

    def grouped(self, f, keys, start=None, end=None):
        return self.backend.grouped(f, keys, start, end)

    # ── Reference / meta ────────────────────────────────────────────
    def meta(self):
        s = self.store
        return {
            "dataset": {
                "name": "U.S. Census Bureau: USA Trade Online port-level trade, and Trade with U.S. Possessions",
                "start": s["months"][0], "end": s["months"][-1], "months": s["months"],
                "flows": s["flow_count"], "is_mock": False, "store": self.backend.name,
                "accessed_on": sorted({src["accessed_on"] for src in s["report"]["sources"]}),
            },
            "coverage": s["coverage"],
            "scopes": [{"scope": sc, "name": SCOPE_LABELS[sc]} for sc in SCOPES if sc in s["coverage"]],
            "modes": [{"mode_id": m, "name": m.capitalize()} for m in MODES],
            "directions": ["import", "export"],
        }

    def ports(self):
        totals = {g["port_id"]: g["value_usd"] for g in self.grouped(ALL, ["port_id"])}
        return sorted(({k: v for k, v in p.items() if k != "census_name"} | {"has_trade": totals.get(pid, 0) > 0}
                       for pid, p in self.store["ports"].items()), key=lambda p: (p["kind"] == "island", p["name"]))

    def partners(self):
        with_trade = {g["partner_id"] for g in self.grouped(ALL, ["partner_id"])}
        return sorted((p for pid, p in self.store["partners"].items() if pid in with_trade),
                      key=lambda p: (p["type"] != "us_district", p["name"]))

    def ingestion_report(self):
        return self.store["report"]

    # ── Map layers (GeoJSON; coordinates are [lon, lat]) ─────────────
    def map_ports(self, f):
        agg = defaultdict(lambda: {**_sums(), "partners": set(), "modes": set()})
        for g in self.grouped(f, ["port_id", "partner_id", "mode", "direction"]):
            a = agg[g["port_id"]]
            _add(a, g)
            a["partners"].add(g["partner_id"])
            a["modes"].add(g["mode"])
        feats = []
        for pid, a in agg.items():
            p = self.store["ports"][pid]
            feats.append({"type": "Feature", "id": pid,
                          "geometry": {"type": "Point", "coordinates": [p["lon"], p["lat"]]},
                          "properties": {"kind": "port", "id": pid, "name": p["name"], "port_kind": p["kind"],
                                         **_rounded(a), "partners": len(a["partners"]), "modes": sorted(a["modes"])}})
        feats.sort(key=lambda ft: (-ft["properties"]["value_usd"], ft["id"]))
        return {"type": "FeatureCollection", "features": feats}

    def map_partners(self, f):
        """Partners with a map position. Value with no position (e.g. low-value mainland shipments) is
        reported in `unmapped_value_usd` so the map can say what it is not showing."""
        agg = defaultdict(lambda: {**_sums(), "ports": set()})
        for g in self.grouped(f, ["partner_id", "port_id", "direction"]):
            a = agg[g["partner_id"]]
            _add(a, g)
            a["ports"].add(g["port_id"])
        feats, unmapped = [], 0
        for pid, a in agg.items():
            p = self.store["partners"][pid]
            if p["lat"] is None:
                unmapped += a["value_usd"]
                continue
            feats.append({"type": "Feature", "id": pid,
                          "geometry": {"type": "Point", "coordinates": [p["lon"], p["lat"]]},
                          "properties": {"kind": "partner", "id": pid, "name": p["name"], "partner_type": p["type"],
                                         **_rounded(a), "ports": len(a["ports"])}})
        feats.sort(key=lambda ft: (-ft["properties"]["value_usd"], ft["id"]))
        return {"type": "FeatureCollection", "features": feats, "unmapped_value_usd": unmapped}

    def map_routes(self, f):
        agg = defaultdict(_sums)
        for g in self.grouped(f, ["partner_id", "port_id", "mode", "scope", "direction"]):
            _add(agg[(g["partner_id"], g["port_id"], g["mode"], g["scope"])], g)
        feats = []
        for (pid, port_id, mode, scope), a in agg.items():
            c, p = self.store["partners"][pid], self.store["ports"][port_id]
            if c["lat"] is None:
                continue
            feats.append({"type": "Feature", "id": f"{pid}__{port_id}__{mode}",
                          "geometry": {"type": "LineString", "coordinates": [[c["lon"], c["lat"]], [p["lon"], p["lat"]]]},
                          "properties": {"partner_id": pid, "partner_name": c["name"], "partner_type": c["type"],
                                         "port_id": port_id, "port_name": p["name"], "mode": mode, "scope": scope,
                                         **_rounded(a)}})
        feats.sort(key=lambda ft: (-ft["properties"]["value_usd"], ft["id"]))
        return {"type": "FeatureCollection", "features": feats}

    # ── KPIs ────────────────────────────────────────────────────────
    def _kpi_values(self, f, start, end):
        rows = self.grouped(f, ["direction", "mode"], start, end)
        partners = len(self.grouped(f, ["country_iso"], start, end))
        return kpi_values(rows, partners)

    def kpis(self, f):
        period = resolve_period(f, self.store["months"], self.store["coverage"])
        cur = self._kpi_values(f, period["current"]["start"], period["current"]["end"])
        prev = (self._kpi_values(f, period["previous"]["start"], period["previous"]["end"])
                if period["previous_has_data"] else None)
        kpis = [{"key": k, "label": label, "unit": unit, "description": desc, "value": cur[k],
                 "previous": prev[k] if prev else None, "change_pct": pct_change(cur[k], prev[k] if prev else None)}
                for k, label, unit, desc in KPI_META]
        return {"filters": f.as_dict(), "period": period, "coverage": self.store["coverage"], "kpis": kpis}

    # ── Comparisons (Objective 5) ───────────────────────────────────
    def by_mode(self, f):
        return {"comparison": "by-mode", "filters": f.as_dict(), "rows": by_mode_rows(self.grouped(f, ["mode"]))}

    def by_scope(self, f):
        """Foreign vs U.S. mainland trade, side by side."""
        groups = self.grouped(f, ["scope", "direction"])
        rows = []
        for sc in SCOPES:
            rows.append({"scope": sc, "name": SCOPE_LABELS[sc], "flows": total(groups, "n", scope=sc),
                         "weight_t": _r(total(groups, "weight_t", scope=sc)),
                         "value_usd": total(groups, "value_usd", scope=sc),
                         "import_weight_t": _r(total(groups, "weight_t", scope=sc, direction="import")),
                         "export_weight_t": _r(total(groups, "weight_t", scope=sc, direction="export")),
                         "import_value_usd": total(groups, "value_usd", scope=sc, direction="import"),
                         "export_value_usd": total(groups, "value_usd", scope=sc, direction="export")})
        return {"comparison": "by-scope", "filters": f.as_dict(), "coverage": self.store["coverage"], "rows": rows}

    def period_over_period(self, f):
        period = resolve_period(f, self.store["months"], self.store["coverage"])
        cur = by_mode_rows(self.grouped(f, ["mode"], period["current"]["start"], period["current"]["end"]))
        prev = by_mode_rows(self.grouped(f, ["mode"], period["previous"]["start"], period["previous"]["end"]))
        rows = []
        for c, p in zip(cur, prev):
            row = {"mode": c["mode"]}
            for k in ("weight_t", "value_usd"):
                cv = c[k]
                pv = p[k] if period["previous_has_data"] else None
                row[k] = {"current": cv, "previous": pv,
                          "change": None if cv is None or pv is None else _r(cv - pv),
                          "change_pct": pct_change(cv, pv)}
            rows.append(row)
        return {"comparison": "period-over-period", "filters": f.as_dict(), "period": period,
                "coverage": self.store["coverage"], "rows": rows}

    def _ranked(self, f, key_field, limit, metric):
        groups = defaultdict(list)
        for g in self.grouped(f, [key_field, "direction", "mode"]):
            groups[g[key_field]].append(g)
        rows = []
        for k, g in groups.items():
            rows.append({
                "id": k,
                "weight_t": _r(total(g, "weight_t")), "value_usd": total(g, "value_usd"),
                "import_weight_t": _r(total(g, "weight_t", direction="import")),
                "export_weight_t": _r(total(g, "weight_t", direction="export")),
                "import_value_usd": total(g, "value_usd", direction="import"),
                "export_value_usd": total(g, "value_usd", direction="export"),
                "weight_by_mode": {m: _r(total(g, "weight_t", mode=m)) for m in MODES},
                "value_by_mode": {m: total(g, "value_usd", mode=m) for m in MODES},
            })
        rows.sort(key=lambda r: (-r[metric], r["id"]))
        return rows[:limit], len(rows)

    def by_port(self, f, limit, metric):
        rows, n = self._ranked(f, "port_id", limit, metric)
        for r in rows:
            p = self.store["ports"][r["id"]]
            r.update({"name": p["name"], "kind": p["kind"]})
        return {"comparison": "by-port", "filters": f.as_dict(), "metric": metric, "total_rows": n, "rows": rows}

    def by_partner(self, f, limit, metric):
        rows, n = self._ranked(f, "partner_id", limit, metric)
        for r in rows:
            p = self.store["partners"][r["id"]]
            r.update({"name": p["name"], "partner_type": p["type"]})
        return {"comparison": "by-partner", "filters": f.as_dict(), "metric": metric, "total_rows": n, "rows": rows}

    def timeseries(self, f, granularity, metric):
        buckets = defaultdict(lambda: {m: 0.0 for m in MODES})
        field = "value_usd" if metric == "value" else "weight_t"
        for g in self.grouped(f, ["period", "mode"]):
            buckets[period_key(g["period"], granularity)][g["mode"]] += g[field]
        keys = sorted({period_key(m, granularity) for m in self.store["months"]
                       if (f.start is None or m >= f.start) and (f.end is None or m <= f.end)})
        series = [{"period": k, **{m: _r(buckets[k][m]) if k in buckets else 0.0 for m in MODES}} for k in keys]
        return {"comparison": "timeseries", "filters": f.as_dict(), "granularity": granularity, "metric": metric,
                "coverage": self.store["coverage"], "series": series}

    # ── Flow records table ──────────────────────────────────────────
    def flows(self, f, limit, offset, sort):
        n, page = self.backend.page(f, limit, offset, sort)
        ports, partners = self.store["ports"], self.store["partners"]
        return {
            "total": n, "limit": limit, "offset": offset, "sort": sort,
            "items": [{**r, "port_name": ports[r["port_id"]]["name"], "partner_name": partners[r["partner_id"]]["name"]}
                      for r in page],
        }
