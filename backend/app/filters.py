"""
filters.py — the shared filter contract. Every data endpoint accepts the same parameters, so
the map, KPIs, comparisons and table always describe the same slice of data.

    scope      international | domestic                     (default: both)
               international = Puerto Rico <-> foreign countries (port-level files)
               domestic      = Puerto Rico <-> U.S. mainland (possessions files)
    modes      comma list of maritime,aerial,other          (default: all)
    start      first month, YYYY-MM, inclusive              (default: first month in the data)
    end        last month, YYYY-MM, inclusive               (default: last month in the data)
    direction  import | export  (from Puerto Rico's view)   (default: both)
    port_id    one Puerto Rico port, e.g. PR-PON            (default: all)
    partner    one partner: country ISO code (CO) or mainland district (US-18)   (default: all)
"""

import re
from dataclasses import dataclass

from fastapi import HTTPException

SCOPES = ("international", "domestic")
MODES = ("maritime", "aerial", "other")
DIRECTIONS = ("import", "export")
MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


@dataclass(frozen=True)
class FlowFilters:
    scope: str | None
    modes: tuple
    start: str | None
    end: str | None
    direction: str | None
    port_id: str | None
    partner: str | None

    def as_dict(self):
        return {"scope": self.scope, "modes": list(self.modes), "start": self.start, "end": self.end,
                "direction": self.direction, "port_id": self.port_id, "partner": self.partner}

    def scopes(self):
        """The data sources this selection can actually draw on.

        An explicit scope wins. Otherwise a port or partner narrows it: mainland shipments are only
        recorded island-wide (port PR-ALL) and their partners are districts (US-xx), so a single
        island port or a foreign partner can only ever match foreign-trade records, and vice versa."""
        if self.scope:
            return (self.scope,)
        if self.port_id:
            return ("domestic",) if self.port_id == "PR-ALL" else ("international",)
        if self.partner:
            return ("domestic",) if self.partner.startswith("US-") else ("international",)
        return SCOPES


def parse_filters(scope=None, modes=None, start=None, end=None, direction=None, port_id=None, partner=None,
                  known_ports=None, known_partners=None):
    """Validate raw query-string values. Raises HTTPException(400) with a message a person can act on."""
    if scope and scope not in SCOPES:
        raise HTTPException(400, "scope must be international or domestic.")

    if modes:
        parsed = tuple(m.strip().lower() for m in modes.split(",") if m.strip())
        bad = [m for m in parsed if m not in MODES]
        if bad:
            raise HTTPException(400, f"Unknown mode(s): {', '.join(bad)}. Use {', '.join(MODES)}.")
        parsed = tuple(m for m in MODES if m in parsed)    # canonical order, no repeats
    else:
        parsed = MODES

    for name, value in (("start", start), ("end", end)):
        if value and not MONTH_RE.match(value):
            raise HTTPException(400, f"{name} must be a month written as YYYY-MM, e.g. 2025-03.")
    if start and end and start > end:
        raise HTTPException(400, "start must be on or before end.")

    if direction and direction not in DIRECTIONS:
        raise HTTPException(400, "direction must be import or export.")
    if port_id and known_ports is not None and port_id not in known_ports:
        raise HTTPException(400, f"Unknown port_id: {port_id}.")
    partner = partner.upper() if partner else None
    if partner and known_partners is not None and partner not in known_partners:
        raise HTTPException(400, f"Unknown partner: {partner}.")

    return FlowFilters(scope or None, parsed, start or None, end or None, direction or None, port_id or None, partner)


def apply_filters(flows, f: FlowFilters, start=None, end=None):
    """Flows matching f. start/end override the filter's months (used for the previous period)."""
    lo = start if start is not None else f.start
    hi = end if end is not None else f.end
    modes = set(f.modes)
    return [fl for fl in flows
            if fl["mode"] in modes
            and (f.scope is None or fl["scope"] == f.scope)
            and (lo is None or fl["period"] >= lo)          # 'YYYY-MM' strings sort like dates
            and (hi is None or fl["period"] <= hi)
            and (f.direction is None or fl["direction"] == f.direction)
            and (f.port_id is None or fl["port_id"] == f.port_id)
            and (f.partner is None or fl["partner_id"] == f.partner)]


def month_index(period):
    y, m = map(int, period.split("-"))
    return y * 12 + (m - 1)


def month_label(index):
    return f"{index // 12}-{index % 12 + 1:02d}"


def covered(coverage, scopes, start, end):
    """True if every scope in `scopes` that exists has data for the whole start..end window."""
    return all(sc not in coverage or (coverage[sc]["start"] <= start and end <= coverage[sc]["end"]) for sc in scopes)


def resolve_period(f: FlowFilters, months, coverage):
    """Current = the filter window (or the whole dataset). Previous = the same number of months just before.

    The previous period only counts as comparable if EVERY data source in the selection covers it.
    Otherwise a source that simply wasn't collected yet would show up as fake growth."""
    start = f.start or months[0]
    end = f.end or months[-1]
    length = month_index(end) - month_index(start) + 1
    prev_end = month_label(month_index(start) - 1)
    prev_start = month_label(month_index(start) - length)
    scopes = f.scopes()
    has_prev = covered(coverage, scopes, prev_start, prev_end)
    missing = [sc for sc in scopes if sc in coverage and not covered(coverage, (sc,), prev_start, prev_end)]
    partial = [sc for sc in scopes if sc in coverage and not covered(coverage, (sc,), start, end)]
    return {
        "current": {"start": start, "end": end, "months": length},
        "previous": {"start": prev_start, "end": prev_end, "months": length},
        "previous_has_data": has_prev,
        "previous_missing_scopes": missing,      # e.g. ['domestic'] if mainland data starts later
        "current_partial_scopes": partial,       # sources that don't cover the whole selected window
    }
