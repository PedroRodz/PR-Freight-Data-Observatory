"""
possessions.py — reads Census "Trade with U.S. Possessions" files (POSHS10M): shipments between
the U.S. mainland and Puerto Rico. This is the island's DOMESTIC trade, which the port-level
foreign-trade files do not include.

Format: fixed-width text, one line per (direction, HS-10 commodity, possession, mainland customs
district), with current-month (_mo) and year-to-date (_yr) figures. Record layout:
https://www.census.gov/foreign-trade/reference/products/layouts/ea695.html

Files may be the .ZIP files exactly as downloaded from Census, or the .txt inside them.

How a line becomes a flow (from Puerto Rico's point of view):
    indicator E + country 9030 (PUERTO RICO)   = shipped mainland -> Puerto Rico  = 'import'
    indicator I + country 9000 (PUERTO TO US)  = shipped Puerto Rico -> mainland  = 'export'
    anything else (USVI, Guam, ...)            = skipped and counted
Commodities are summed up to (direction, month, mainland district) and split by mode like the
port-level data: vessel -> maritime, air -> aerial, remainder of total value -> other.
"""

import zipfile
from collections import defaultdict
from pathlib import Path

# (name, start, end) — 1-based inclusive positions from the Census layout
TEXT_FIELDS = [("indicator", 1, 1), ("commodity", 2, 11), ("cty_code", 62, 65), ("dist", 101, 102),
               ("dist_name", 103, 137), ("year", 144, 147), ("month", 148, 149)]
NUMBER_NAMES = ["cards", "qy1", "qy2", "value", "air_val", "air_swt", "ves_val", "ves_swt"]
NUMBERS_START = 150      # 8 month fields then 8 year-to-date fields, 12 characters each
MIN_LENGTH = 341

DIRECTION = {("E", "9030"): "import", ("I", "9000"): "export"}
PR_PORT_ID = "PR-ALL"    # mainland trade is reported for Puerto Rico as a whole


def parse_line(line):
    r = {name: line[a - 1:b].strip() for name, a, b in TEXT_FIELDS}
    pos = NUMBERS_START - 1
    for period in ("mo", "yr"):
        for n in NUMBER_NAMES:
            r[f"{n}_{period}"] = int(line[pos:pos + 12])
            pos += 12
    return r


def iter_files(folder):
    """Yield (file name, list of text lines) for every .txt or .zip in folder, oldest month first."""
    paths = sorted(p for p in Path(folder).glob("*") if p.suffix.lower() in (".txt", ".zip"))
    for p in paths:
        if p.suffix.lower() == ".zip":
            with zipfile.ZipFile(p) as z:
                for name in sorted(n for n in z.namelist() if n.lower().endswith(".txt")):
                    yield p.name, z.read(name).decode("latin-1").splitlines()
        else:
            yield p.name, p.read_text(encoding="latin-1").splitlines()


def ingest_possessions(folder, districts, problems):
    """Returns (flows, stats). `districts` maps Census district code -> partner dict."""
    stats = {
        "folder": Path(folder).name, "files": 0, "lines_read": 0, "malformed_lines": 0,
        "other_possessions_skipped": 0, "zero_month_skipped": 0, "duplicate_lines": 0,
        "unknown_district": 0, "lines_used": 0, "months": [],
        "flows_created": {"maritime": 0, "aerial": 0, "other": 0}, "flows_missing_weight": 0,
        "other_value_usd": 0, "unmapped_value_usd": 0, "negative_remainder": 0, "ytd_check_mismatches": 0,
    }
    agg = defaultdict(lambda: {"value": 0, "ves_val": 0, "ves_swt": 0, "air_val": 0, "air_swt": 0})
    month_sum = defaultdict(int)              # (year, direction, district) -> sum of monthly values we used
    latest = {}                               # year -> (latest month, {(direction, district): year-to-date value})
    seen = set()
    period_file = {}                          # month -> the file its lines came from

    def note(reason, detail):
        if sum(1 for p in problems if p["reason"] == reason) < 3:
            problems.append({"file": stats["folder"], "reason": reason, "detail": detail})

    for fname, lines in iter_files(folder):
        stats["files"] += 1
        file_ytd = defaultdict(int)
        file_period = None
        for line in lines:
            if not line.strip():
                continue
            stats["lines_read"] += 1
            if len(line) < MIN_LENGTH:
                stats["malformed_lines"] += 1
                note("malformed_line", f"{fname}: line shorter than {MIN_LENGTH} characters")
                continue
            try:
                r = parse_line(line)
            except ValueError:
                stats["malformed_lines"] += 1
                note("malformed_line", f"{fname}: a number field is not numeric")
                continue

            direction = DIRECTION.get((r["indicator"], r["cty_code"]))
            if direction is None:
                stats["other_possessions_skipped"] += 1
                continue

            period = f"{r['year']}-{r['month']}"
            file_period = period
            file_ytd[(direction, r["dist"])] += r["value_yr"]

            if not (r["value_mo"] or r["ves_swt_mo"] or r["air_swt_mo"]):
                stats["zero_month_skipped"] += 1      # line kept only for its year-to-date figures
                continue

            key = (direction, r["commodity"], r["dist"], period)
            if key in seen:
                stats["duplicate_lines"] += 1
                note("duplicate", f"{fname}: {direction} HS {r['commodity']} district {r['dist']} {period}")
                continue
            seen.add(key)

            partner = districts.get(r["dist"])
            if partner is None:
                stats["unknown_district"] += 1
                note("unknown_district", f"{fname}: district {r['dist']} {r['dist_name']}; add it to us_districts.csv")
                continue

            stats["lines_used"] += 1
            month_sum[(r["year"], direction, r["dist"])] += r["value_mo"]
            a = agg[(direction, period, partner["partner_id"])]
            period_file.setdefault(period, fname)       # the raw file each month's flows come from
            for k in ("value", "ves_val", "ves_swt", "air_val", "air_swt"):
                a[k] += r[f"{k}_mo"]

        if file_period:
            year, month = file_period.split("-")
            if year not in latest or month >= latest[year][0]:
                latest[year] = (month, dict(file_ytd))

    # Cross-check: the latest file's year-to-date total == the sum of the monthly figures we read,
    # but only for years where we have every month from January (otherwise the check can't work).
    for year, (last, year_to_date) in latest.items():
        have = {p for (_, p, _) in agg if p.startswith(year)}
        if have != {f"{year}-{m:02d}" for m in range(1, int(last) + 1)}:
            continue
        for (direction, dist), v in year_to_date.items():
            summed = month_sum.get((year, direction, dist), 0)
            if dist in districts and v != summed:
                stats["ytd_check_mismatches"] += 1
                note("ytd_check_mismatch", f"{year} {direction} district {dist}: year-to-date {v} vs months {summed}")

    by_pid = {p["partner_id"]: p for p in districts.values()}
    flows = []
    for (direction, period, pid), a in sorted(agg.items()):
        partner = by_pid[pid]
        base = {"scope": "domestic", "direction": direction, "period": period, "port_id": PR_PORT_ID,
                "country_iso": "US", "partner_id": pid, "partner_type": "us_district",
                "containerized_weight_t": None, "containerized_value_usd": None, "source_file": period_file[period]}

        def add(mode, weight_kg, value):
            weight_t = round(weight_kg / 1000, 3) if weight_kg else None
            flows.append({**base, "flow_id": f"{direction}-{period}-{PR_PORT_ID}-{pid}-{mode}", "mode": mode,
                          "weight_t": weight_t, "value_usd": value})
            stats["flows_created"][mode] += 1
            if mode != "other" and weight_t is None and value > 0:
                stats["flows_missing_weight"] += 1
            if partner["lat"] is None:
                stats["unmapped_value_usd"] += value

        if a["ves_val"] or a["ves_swt"]:
            add("maritime", a["ves_swt"], a["ves_val"])
        if a["air_val"] or a["air_swt"]:
            add("aerial", a["air_swt"], a["air_val"])
        remainder = a["value"] - a["ves_val"] - a["air_val"]
        if remainder > 0:
            add("other", None, remainder)
            stats["other_value_usd"] += remainder
        elif remainder < 0:
            stats["negative_remainder"] += 1

    stats["months"] = sorted({f["period"] for f in flows})
    return flows, stats
