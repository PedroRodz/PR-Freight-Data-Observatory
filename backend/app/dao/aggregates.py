"""Pure aggregation helpers over flow records. No I/O, so tests can recompute every number by hand."""

from collections import defaultdict

from app.filters import MODES


def weight(flows):
    """Total tonnes. Flows with unknown weight (other / missing) contribute nothing."""
    return sum(f["weight_t"] for f in flows if f["weight_t"] is not None)


def value(flows):
    return sum(f["value_usd"] for f in flows)


def kpi_values(flows):
    weighed = [f for f in flows if f["weight_t"] is not None]
    w = weight(weighed)
    imp = weight(f for f in weighed if f["direction"] == "import")
    exp = weight(f for f in weighed if f["direction"] == "export")
    # Containerized detail only exists in the port-level (international) data
    sea = [f for f in weighed if f["mode"] == "maritime" and f["containerized_weight_t"] is not None]
    sea_w = weight(sea)
    return {
        "weight_t": round(w, 1),
        "value_usd": value(flows),
        "value_per_t": round(value(weighed) / w, 2) if w else None,     # only flows that HAVE a weight
        "partners": len({f["country_iso"] for f in flows}),      # the U.S. mainland counts as one partner
        "import_share_pct": round(100 * imp / (imp + exp), 1) if (imp + exp) else None,
        "containerized_share_pct": round(100 * sum(f["containerized_weight_t"] or 0 for f in sea) / sea_w, 1) if sea_w else None,
    }


def by_mode_rows(flows):
    groups = defaultdict(list)
    for f in flows:
        groups[f["mode"]].append(f)
    total_w, total_v = weight(flows), value(flows)
    rows = []
    for mode in MODES:
        g = groups.get(mode, [])
        w, v = weight(g), value(g)
        weighed_v = value(f for f in g if f["weight_t"] is not None)
        rows.append({
            "mode": mode,
            "flows": len(g),
            "weight_t": round(w, 1) if mode != "other" else None,     # 'other' never has weight
            "value_usd": v,
            "weight_share_pct": round(100 * w / total_w, 1) if total_w and mode != "other" else None,
            "value_share_pct": round(100 * v / total_v, 1) if total_v else 0.0,
            "value_per_t": round(weighed_v / w, 2) if w else None,
        })
    return rows


def pct_change(current, previous):
    if previous in (None, 0) or current is None:
        return None
    return round(100 * (current - previous) / previous, 1)


def period_key(period, granularity):
    year, month = period[:4], int(period[5:7])
    if granularity == "year":
        return year
    if granularity == "quarter":
        return f"{year}-Q{(month - 1) // 3 + 1}"
    return period
