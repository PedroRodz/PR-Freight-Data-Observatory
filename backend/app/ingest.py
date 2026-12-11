"""
ingest.py — turns raw Census port-level files into clean monthly FLOW records.

Pipeline, for every column of every file:

    read (census.read_census_wide)
      -> skip empty records                       (no value and no weight at all)
      -> set aside ANNUAL totals                  (kept only to cross-check the months)
      -> de-duplicate on (country, port, month)   (identical copy: drop; different values: conflict)
      -> look up port and country                 (unknown -> rejected and reported)
      -> split into flows by transport mode       (maritime = vessel, aerial = air, other = remainder)
      -> normalize units                          (kg -> tonnes; '' -> None)
    then cross-check: every annual total must equal the sum of its months.

Nothing is dropped silently: every record ends up either in a flow or in a counter in the report.

Policies (decided for this prototype; change them here if the team decides otherwise):
  * Containerized weight/value is PART of vessel, stored as a detail of the maritime flow.
  * Value with no weight is kept (weight_t = None) and counted as 'flows_missing_weight'.
  * Value not explained by vessel + air becomes an 'other' flow: value only, weight unknown.
"""

import csv
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from app.census import accessed_on, measure_key, parse_time, read_census_wide, to_number
from app.possessions import ingest_possessions

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
CENSUS_DIR = DATA_DIR / "raw" / "census"
POSSESSIONS_DIR = DATA_DIR / "raw" / "census_possessions"
REFERENCE_DIR = DATA_DIR / "reference"

MEASURE_KEYS = ("total_value_usd", "vessel_value_usd", "containerized_value_usd",
                "vessel_weight_kg", "containerized_weight_kg", "air_value_usd", "air_weight_kg")


class ReferenceDataError(ValueError):
    """A reference table has an entry that can't be right (e.g. a latitude of 95). Stops the build."""


PR_BOUNDS = (17.5, 18.7, -68.0, -65.0)      # lat_min, lat_max, lon_min, lon_max: a box around Puerto Rico


def check_coordinates(kind, entries, inside=None):
    """entries: iterable of (name, lat, lon); lat/lon may be None for 'no position' (allowed).
    Rejects latitudes outside -90..90, longitudes outside -180..180, and, when `inside` is given
    (lat_min, lat_max, lon_min, lon_max), points outside that box. The box catches swapped lat/lon,
    which a range check alone cannot (e.g. 18, -66 swapped is -66, 18: a valid-looking point)."""
    bad = []
    for name, lat, lon in entries:
        if lat is None and lon is None:
            continue
        if lat is None or lon is None:
            bad.append(f"{name}: only one of lat/lon is set")
        elif not -90 <= lat <= 90 or not -180 <= lon <= 180:
            bad.append(f"{name}: ({lat}, {lon}) is outside the valid range")
        elif inside and not (inside[0] <= lat <= inside[1] and inside[2] <= lon <= inside[3]):
            bad.append(f"{name}: ({lat}, {lon}) is outside the expected area (swapped lat/lon?)")
    if bad:
        raise ReferenceDataError(f"Invalid coordinates in {kind}: " + "; ".join(bad))


def load_ports(path=REFERENCE_DIR / "ports.csv"):
    """All ports by port_id. Rows with a census_name can be matched to Census port text."""
    with open(path, encoding="utf-8", newline="") as f:
        return {row["port_id"]: {"port_id": row["port_id"], "census_name": row["census_name"], "name": row["name"],
                                 "kind": row["kind"], "lat": float(row["lat"]), "lon": float(row["lon"]), "note": row["note"]}
                for row in csv.DictReader(f)}


def load_us_districts(path=REFERENCE_DIR / "us_districts.csv"):
    """Census customs district code -> mainland partner. Several codes can share one partner (US-UNSPEC)."""
    if not Path(path).exists():
        return {}
    with open(path, encoding="utf-8", newline="") as f:
        return {row["district_code"]: {"partner_id": row["partner_id"], "name": row["name"],
                                       "lat": float(row["lat"]) if row["lat"] else None,
                                       "lon": float(row["lon"]) if row["lon"] else None, "note": row["note"]}
                for row in csv.DictReader(f)}


def load_countries(path=REFERENCE_DIR / "countries.csv"):
    with open(path, encoding="utf-8", newline="") as f:
        return {row["census_name"]: {"iso": row["iso"], "name": row["census_name"],
                                     "lat": float(row["lat"]), "lon": float(row["lon"]), "match": row["match"]}
                for row in csv.DictReader(f)}


def direction_of(path, source_line):
    """Imports or exports? Taken from the file name (Census names downloads '...Imports.csv' / '...Exports.csv')."""
    name = Path(path).name.lower()
    if "import" in name:
        return "import"
    if "export" in name:
        return "export"
    raise ValueError(f"{path}: can't tell whether this is an imports or exports file from its name")


def new_source_stats(path, direction, source_line):
    return {
        "file": Path(path).name,
        "direction": direction,
        "accessed_on": accessed_on(source_line),
        "columns_read": 0,
        "empty_skipped": 0,
        "annual_totals_set_aside": 0,
        "duplicates_removed": 0,
        "conflicting_duplicates": 0,
        "unknown_port": 0,
        "unknown_country": 0,
        "unknown_time_label": 0,
        "monthly_records_used": 0,
        "flows_created": {"maritime": 0, "aerial": 0, "other": 0},
        "flows_missing_weight": 0,
        "other_value_usd": 0,
        "negative_remainder": 0,
        "containerized_exceeds_vessel": 0,
        "annual_check_mismatches": 0,
    }


def ingest_file(path, ports, countries, problems):
    """Ingest one Census port-level file. `ports` is keyed by Census port name.
    Returns (flows, stats). Appends example problems to `problems`."""
    source_line, records = read_census_wide(path)
    direction = direction_of(path, source_line)
    stats = new_source_stats(path, direction, source_line)
    measure_names = [k for k in records[0] if k not in ("Commodity", "Country", "Port", "Time")] if records else []

    seen_monthly, seen_annual = {}, {}
    month_sums = defaultdict(int)        # (country, port, year) -> sum of monthly total value
    flows = []

    def note(reason, r, detail=""):
        if sum(1 for p in problems if p["reason"] == reason) < 3:      # keep a few examples per reason
            problems.append({"file": stats["file"], "reason": reason, "country": r["Country"],
                             "port": r["Port"], "time": r["Time"], "detail": detail})

    for r in records:
        stats["columns_read"] += 1
        m = {measure_key(name): to_number(r[name]) for name in measure_names}
        for k in MEASURE_KEYS:
            m.setdefault(k, None)

        if not any(m.values()):
            stats["empty_skipped"] += 1
            continue

        kind, period = parse_time(r["Time"])
        key = (r["Country"], r["Port"], period)

        if kind == "unknown":
            stats["unknown_time_label"] += 1
            note("unknown_time_label", r)
            continue

        if kind == "year":
            stats["annual_totals_set_aside"] += 1
            if key in seen_annual:            # the duplicated-country problem affects annual columns too
                continue
            seen_annual[key] = m
            continue

        # ── monthly record ────────────────────────────────────────────
        if key in seen_monthly:
            if seen_monthly[key] == m:
                stats["duplicates_removed"] += 1
                note("duplicate", r, "identical copy dropped")
            else:
                stats["conflicting_duplicates"] += 1
                note("conflicting_duplicate", r, "same port/country/month with different values; first kept")
            continue
        seen_monthly[key] = m

        port = ports.get(r["Port"])
        if port is None:
            stats["unknown_port"] += 1
            note("unknown_port", r)
            continue
        country = countries.get(r["Country"])
        if country is None:
            stats["unknown_country"] += 1
            note("unknown_country", r, "add it to data/reference/country_fixes.csv and rebuild countries.csv")
            continue

        stats["monthly_records_used"] += 1
        month_sums[(r["Country"], r["Port"], period[:4])] += m["total_value_usd"] or 0

        base = {"scope": "international", "direction": direction, "period": period, "port_id": port["port_id"],
                "country_iso": country["iso"], "partner_id": country["iso"], "partner_type": "country",
                "source_file": stats["file"]}

        def add_flow(mode, weight_kg, value_usd, extra=None):
            weight_t = round(weight_kg / 1000, 3) if weight_kg else None
            flow = {**base, "flow_id": f"{direction}-{period}-{port['port_id']}-{country['iso']}-{mode}",
                    "mode": mode, "weight_t": weight_t, "value_usd": value_usd or 0,
                    "containerized_weight_t": None, "containerized_value_usd": None, **(extra or {})}
            flows.append(flow)
            stats["flows_created"][mode] += 1
            if mode != "other" and weight_t is None and (value_usd or 0) > 0:
                stats["flows_missing_weight"] += 1
                note("missing_weight", r, f"{mode}: value recorded but no weight")

        if m["vessel_value_usd"] or m["vessel_weight_kg"]:
            cw = m["containerized_weight_kg"]
            if (cw and m["vessel_weight_kg"] and cw > m["vessel_weight_kg"]) or \
               (m["containerized_value_usd"] and m["vessel_value_usd"] and m["containerized_value_usd"] > m["vessel_value_usd"]):
                # containerized cargo is PART of vessel cargo, so it can't be larger; keep the data, flag the record
                stats["containerized_exceeds_vessel"] += 1
                note("containerized_exceeds_vessel", r, "containerized weight or value is larger than the vessel total it belongs to")
            add_flow("maritime", m["vessel_weight_kg"], m["vessel_value_usd"], {
                "containerized_weight_t": round(cw / 1000, 3) if cw else 0.0,
                "containerized_value_usd": m["containerized_value_usd"] or 0,
            })
        if m["air_value_usd"] or m["air_weight_kg"]:
            add_flow("aerial", m["air_weight_kg"], m["air_value_usd"])

        remainder = (m["total_value_usd"] or 0) - (m["vessel_value_usd"] or 0) - (m["air_value_usd"] or 0)
        if remainder > 0:
            add_flow("other", None, remainder)
            stats["other_value_usd"] += remainder
        elif remainder < 0:
            stats["negative_remainder"] += 1
            note("negative_remainder", r, "vessel + air value exceeds total value")

    # Cross-check: annual total == sum of its months (only where both port and country were usable)
    for (country, port, year), m in seen_annual.items():
        if port in ports and country in countries:
            if (m["total_value_usd"] or 0) != month_sums.get((country, port, year), 0):
                stats["annual_check_mismatches"] += 1
                note("annual_check_mismatch", {"Country": country, "Port": port, "Time": year},
                     f"annual {m['total_value_usd']} vs months {month_sums.get((country, port, year), 0)}")

    return flows, stats


def run_ingestion(census_dir=CENSUS_DIR, ports_path=REFERENCE_DIR / "ports.csv",
                  countries_path=REFERENCE_DIR / "countries.csv", possessions_dir=POSSESSIONS_DIR,
                  districts_path=REFERENCE_DIR / "us_districts.csv"):
    """Ingest every port-level CSV in census_dir (foreign trade) and every possessions file in
    possessions_dir (U.S. mainland trade, optional). Returns a dict with ports, partners,
    countries, flows and the report."""
    ports = load_ports(ports_path)
    check_coordinates("ports", ((p["port_id"], p["lat"], p["lon"]) for p in ports.values()), inside=PR_BOUNDS)
    ports_by_census = {p["census_name"]: p for p in ports.values() if p["census_name"]}
    countries = load_countries(countries_path)
    check_coordinates("countries", ((c["name"], c["lat"], c["lon"]) for c in countries.values()))
    districts = load_us_districts(districts_path)
    check_coordinates("U.S. districts", ((d["name"], d["lat"], d["lon"]) for d in districts.values()))
    problems, sources, flows = [], [], []

    files = sorted(Path(census_dir).glob("*.csv"))
    if not files:
        raise FileNotFoundError(f"No Census port-level CSV files found in {census_dir}")
    for path in files:
        f, s = ingest_file(path, ports_by_census, countries, problems)
        flows.extend(f)
        sources.append(s)

    domestic_stats = None
    if possessions_dir and Path(possessions_dir).exists() and any(Path(possessions_dir).iterdir()):
        f, domestic_stats = ingest_possessions(possessions_dir, districts, problems)
        flows.extend(f)

    flows.sort(key=lambda fl: (fl["period"], fl["scope"], fl["direction"], fl["port_id"], fl["partner_id"], fl["mode"]))

    # Partners: every country, plus every mainland district partner
    country_by_iso = {c["iso"]: {"iso": c["iso"], "name": c["name"]} for c in countries.values()}
    partners = {c["iso"]: {"partner_id": c["iso"], "name": c["name"], "type": "country", "country_iso": c["iso"],
                           "lat": c["lat"], "lon": c["lon"], "note": f"Country center point ({c['match']} match)"}
                for c in countries.values()}
    if domestic_stats is not None:
        country_by_iso["US"] = {"iso": "US", "name": "United States (mainland)"}
        for d in districts.values():
            partners[d["partner_id"]] = {"partner_id": d["partner_id"], "name": d["name"], "type": "us_district",
                                         "country_iso": "US", "lat": d["lat"], "lon": d["lon"], "note": d["note"]}

    totals = {k: sum(s[k] for s in sources) for k in (
        "columns_read", "empty_skipped", "annual_totals_set_aside", "duplicates_removed",
        "conflicting_duplicates", "unknown_port", "unknown_country", "unknown_time_label",
        "monthly_records_used", "flows_missing_weight", "other_value_usd", "negative_remainder",
        "containerized_exceeds_vessel", "annual_check_mismatches")}
    totals["flows_created"] = {mode: sum(s["flows_created"][mode] for s in sources) for mode in ("maritime", "aerial", "other")}

    coverage = {}
    for scope in ("international", "domestic"):
        months = sorted({fl["period"] for fl in flows if fl["scope"] == scope})
        if months:
            coverage[scope] = {"start": months[0], "end": months[-1], "months": len(months)}

    report = {
        "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "pipeline": "census-v2",
        "flows": len(flows),
        "flows_by_scope": {sc: sum(1 for fl in flows if fl["scope"] == sc) for sc in ("international", "domestic")},
        "coverage": coverage,
        "totals": totals,
        "sources": sources,
        "domestic": domestic_stats,
        "reference": {
            "ports": len(ports),
            "countries": len(countries),
            "countries_by_match": {how: sum(1 for c in countries.values() if c["match"] == how)
                                   for how in ("exact", "alias", "manual")},
            "us_district_partners": len({d["partner_id"] for d in districts.values()}) if domestic_stats else 0,
        },
        "problem_examples": problems,
        "policies": [
            "Annual total columns are not used as data; they are checked against the sum of their months.",
            "Identical duplicate records are dropped; duplicates with different values keep the first and are reported.",
            "Containerized weight and value are part of vessel (maritime) freight, not a separate mode.",
            "Value with no recorded weight is kept; it counts toward value but not toward weight.",
            "Value not carried by vessel or air is kept as 'other' (value only, weight unknown).",
            "A record whose containerized weight or value exceeds its vessel total is kept and flagged in the report.",
            "U.S. mainland trade is summed over all commodities by month and mainland customs district, "
            "and is assigned to Puerto Rico as a whole because the source does not give the Puerto Rico port.",
        ],
    }
    return {"ports": ports, "partners": partners, "countries": country_by_iso, "flows": flows, "report": report}


if __name__ == "__main__":
    import json
    result = run_ingestion()
    print(json.dumps({k: v for k, v in result["report"].items() if k not in ("problem_examples", "sources")}, indent=2))
    print(f"\n{len(result['flows']):,} flows")
