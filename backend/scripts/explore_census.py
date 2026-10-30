"""
explore_census.py
Reads one USA Trade Online "port-level" CSV and prints a summary, so we understand
the data before writing any ingestion code.

Usage (from the backend folder):
    python -m scripts.explore_census data/raw/census/port_imports_2023_2025.csv
"""

import sys
from collections import Counter, defaultdict

from app.census import measure_key, read_census_wide, to_number   # shared with ingestion


def main(path):
    source_line, records = read_census_wide(path)
    dims = ("Commodity", "Country", "Port", "Time")
    measures = [k for k in records[0] if k not in dims]

    print(source_line)
    print(f"Records (columns in the file): {len(records):,}")
    for d in dims:
        print(f"  {d:<10} {len({r[d] for r in records}):>4} distinct values")
    print("Measures:")
    for m in measures:
        print(f"  {measure_key(m):<26} <- {m}")

    # Rename measures to short keys and convert text to numbers
    clean = []
    for r in records:
        row = {"country": r["Country"], "port": r["Port"], "time": r["Time"]}
        for m in measures:
            row[measure_key(m)] = to_number(r[m])
        clean.append(row)

    has_data = [r for r in clean if any(r[k] for k in r if k.endswith(("_usd", "_kg")))]
    annual = [r for r in has_data if r["time"].isdigit()]          # "2025"
    monthly = [r for r in has_data if not r["time"].isdigit()]     # "January 2025"
    print(f"\nRecords with any non-zero value: {len(has_data):,} "
          f"({len(monthly):,} monthly + {len(annual):,} annual totals)")

    # Check 1: annual total == sum of its 12 months, for every (country, port, year)
    year_sum = defaultdict(int)
    for r in monthly:
        year_sum[(r["country"], r["port"], r["time"][-4:])] += r["total_value_usd"] or 0
    mismatches = sum(1 for r in annual
                     if (r["total_value_usd"] or 0) != year_sum[(r["country"], r["port"], r["time"])])
    print(f"Annual totals that differ from the sum of their months: {mismatches}")

    # Check 2: containerized should never exceed vessel (it is a PART of vessel)
    bad_cont = sum(1 for r in monthly
                   if (r["containerized_weight_kg"] or 0) > (r["vessel_weight_kg"] or 0))
    print(f"Records where containerized weight > vessel weight: {bad_cont}")

    # Check 3: value that is neither vessel nor air (other transport methods)
    other = [(r["total_value_usd"] or 0) - (r["vessel_value_usd"] or 0) - (r["air_value_usd"] or 0) for r in monthly]
    print(f"Records with value not explained by vessel + air: {sum(1 for x in other if x)} "
          f"(${sum(other):,} in total)")

    # Check 4: value but no weight
    no_weight = sum(1 for r in monthly
                    if (r["total_value_usd"] or 0) > 0 and not (r["vessel_weight_kg"] or r["air_weight_kg"]))
    print(f"Records with value but no weight: {no_weight}")

    # Totals per year (monthly records only, so nothing is counted twice)
    print("\nPer year:")
    for year in sorted({r["time"][-4:] for r in monthly}):
        rows = [r for r in monthly if r["time"].endswith(year)]
        tonnes = sum((r["vessel_weight_kg"] or 0) + (r["air_weight_kg"] or 0) for r in rows) / 1000
        value = sum(r["total_value_usd"] or 0 for r in rows)
        print(f"  {year}: {tonnes:>12,.0f} t   ${value / 1e9:6.2f} B   {len(rows):,} records")

    by_port, by_country = Counter(), Counter()
    for r in monthly:
        t = ((r["vessel_weight_kg"] or 0) + (r["air_weight_kg"] or 0)) / 1000
        by_port[r["port"]] += t
        by_country[r["country"]] += t
    print("\nTop ports by weight (t):")
    for name, t in by_port.most_common(5):
        print(f"  {name:<45} {t:>12,.0f}")
    print("Top partner countries by weight (t):")
    for name, t in by_country.most_common(5):
        print(f"  {name:<45} {t:>12,.0f}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m scripts.explore_census <path to census csv>")
    main(sys.argv[1])
