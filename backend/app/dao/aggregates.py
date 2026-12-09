"""
Pure aggregation helpers over GROUPED rows (see backends.py for what a group row carries).
No I/O, so the same code turns either backend's sums into the API's numbers, and tests can
recompute every number by hand from the raw flows.
"""

from app.filters import MODES


def total(rows, field, **match):
    """Sum `field` over the group rows whose keys equal `match`, e.g. total(rows, "weight_t", direction="import")."""
    return sum(r[field] for r in rows if all(r[k] == v for k, v in match.items()))


def kpi_values(rows, partners):
    """rows: grouped by (direction, mode). partners: number of distinct partner countries
    (the U.S. mainland counts as one), which a sum can't give, so the caller counts it."""
    w = total(rows, "weight_t")
    imp = total(rows, "weight_t", direction="import")
    exp = total(rows, "weight_t", direction="export")
    weighed_v = total(rows, "weighed_value_usd")
    # Containerized detail only exists for foreign sea freight (port-level files)
    cont = total(rows, "cont_weight_t", mode="maritime")
    cont_base = total(rows, "cont_base_weight_t", mode="maritime")
    return {
        "weight_t": round(w, 1),
        "value_usd": total(rows, "value_usd"),
        "value_per_t": round(weighed_v / w, 2) if w else None,      # only flows that HAVE a weight
        "partners": partners,
        "import_share_pct": round(100 * imp / (imp + exp), 1) if (imp + exp) else None,
        "containerized_share_pct": round(100 * cont / cont_base, 1) if cont_base else None,
    }


def by_mode_rows(rows):
    """rows: grouped by mode (or by mode plus anything else, which is summed over)."""
    total_w, total_v = total(rows, "weight_t"), total(rows, "value_usd")
    out = []
    for mode in MODES:
        n = total(rows, "n", mode=mode)
        w, v = total(rows, "weight_t", mode=mode), total(rows, "value_usd", mode=mode)
        weighed_v = total(rows, "weighed_value_usd", mode=mode)
        out.append({
            "mode": mode,
            "flows": n,
            "weight_t": round(w, 1) if mode != "other" else None,     # 'other' never has weight
            "value_usd": v,
            "weight_share_pct": round(100 * w / total_w, 1) if total_w and mode != "other" else None,
            "value_share_pct": round(100 * v / total_v, 1) if total_v else 0.0,
            "value_per_t": round(weighed_v / w, 2) if w else None,
        })
    return out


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
