"""
insights_dao.py: runs the smart agent (app/insights.py) on the filtered flows.

The flows come from the same backend as every other endpoint (dao/backends.py): PostgreSQL or the
in-memory store, chosen by DATA_STORE. The agent therefore sees the same numbers as the dashboard
whichever store runs, and a database outage or simulated failure is reported the same way.

Results are cached per filter combination: the data only changes when the service restarts, so the
same filters always give the same findings. The agent is deliberately isolated: if it fails, the
handler turns that into a 503 for /insights only, and every other endpoint keeps working.

Failure simulation for testing the interface's graceful degradation:  FO_SIMULATE_FAIL=agent
"""

from functools import lru_cache

from app import insights
from app.dao.backends import get_backend
from app.filters import FlowFilters, covered, month_index, month_label
from app.store import simulated_failures

# Grouping by all of these gives exactly one row per flow (month x port x partner x direction x mode),
# so the agent works on the same unit as the rest of the system, with SQL doing the filtering.
FLOW_KEYS = ["scope", "direction", "period", "port_id", "partner_id", "country_iso", "mode"]
US_NAME = "United States (mainland)"


class InsightsUnavailable(Exception):
    pass


def _year_before(period):
    return f"{int(period[:4]) - 1}-{period[5:7]}"


def _flows(backend, f, start, end):
    """The flows for these filters and months, as the plain records the agent analyses."""
    flows = []
    for g in backend.grouped(f, FLOW_KEYS, start, end):
        g["weight_t"] = None if g["missing_weight"] else g["weight_t"]     # unknown weight stays unknown
        flows.append(g)
    return flows


@lru_cache(maxsize=256)
def _compute(f: FlowFilters):
    backend = get_backend()
    ref = backend.reference()
    months, coverage = ref["months"], ref["coverage"]
    start, end = f.start or months[0], f.end or months[-1]
    ystart, yend = _year_before(start), _year_before(end)
    length = month_index(end) - month_index(start) + 1
    months_now = [month_label(month_index(start) + i) for i in range(length)]

    now = _flows(backend, f, start, end)
    scopes = f.scopes()

    before, now_compare, note, compared = None, None, None, None
    usable = [sc for sc in scopes if sc in coverage and covered(coverage, (sc,), ystart, yend)]
    if usable:
        sub = FlowFilters(f.scope, f.modes, f.start, f.end, f.direction, f.port_id, f.partner)
        before = [fl for fl in _flows(backend, sub, ystart, yend) if fl["scope"] in usable]
        compared = {"start": ystart, "end": yend}
        if len(usable) < len(scopes):
            now_compare = [fl for fl in now if fl["scope"] in usable]
            missing = [sc for sc in scopes if sc not in usable]
            note = ("The year-over-year comparison covers foreign trade only: "
                    + ("U.S. mainland" if "domestic" in missing else "the selected source")
                    + " data has no earlier year.")
    else:
        note = "No data exists for the same months a year earlier, so no year-over-year comparison is shown."

    partners = ref["partners"]

    def partner_name(iso):
        return partners[iso]["name"] if iso in partners else (US_NAME if iso == "US" else iso)

    result = insights.analyze(
        now, before, start=start, end=end, months_now=months_now,
        partner_name=partner_name,
        port_name=lambda pid: ref["ports"][pid]["name"],
        compare_partners=f.partner is None, compare_ports=f.port_id is None,
        comparison_note=note, now_compare=now_compare,
        compare_noun="Foreign trade" if now_compare is not None else "Trade")
    if before and note:
        result["notes"].insert(0, note)

    return {
        "filters": f.as_dict(),
        "period": {"current": {"start": start, "end": end, "months": length}, "compared_with": compared},
        "findings": result["findings"],
        "notes": result["notes"],
        "groups_status": result["groups_status"],
        "method": {
            "comparison": "Selected months against the same months one year earlier",
            "minimum_earlier_value_usd": insights.MIN_PREVIOUS_VALUE_USD,
            "minimum_move_pct": insights.MIN_MOVE_PCT,
            "grouping": "k-means on standardized partner profiles, groups chosen by silhouette score, "
                        "checked against hierarchical clustering",
        },
        "disclaimer": "These are statistical patterns in monthly Census data. They describe what changed, not why.",
    }


class InsightsDAO:

    def __init__(self):
        get_backend()          # raises DatabaseUnavailable on an outage, like every other endpoint
        if "agent" in simulated_failures():
            raise InsightsUnavailable("Simulated agent failure (FO_SIMULATE_FAIL=agent)")

    def insights(self, f: FlowFilters):
        return _compute(f)
