"""
build_countries.py
Builds data/reference/countries.csv: one row per partner country that appears in the
Census files, with an ISO code and a map position (the country's centroid).

Inputs
  data/raw/census/*.csv                              country names, as Census writes them
  data/raw/reference/world_countries_centroids.csv   centroids (MIT licence, gavinr/world-countries-centroids)
  data/reference/country_fixes.csv                   names that differ between the two, plus manual coordinates

Usage (from the backend folder):
    python -m scripts.build_countries
"""

import csv
import sys
from pathlib import Path

from app.census import read_census_wide   # shared with ingestion

BACKEND = Path(__file__).resolve().parent.parent
DATA = BACKEND / "data"


def census_country_names():
    """Every country name that has at least one non-empty value in any Census file."""
    names = set()
    for path in sorted((DATA / "raw" / "census").glob("*.csv")):
        _, records = read_census_wide(path)
        for r in records:
            measures = [v for k, v in r.items() if k not in ("Commodity", "Country", "Port", "Time")]
            if any(v not in ("", "0") for v in measures):
                names.add(r["Country"])
    return names


def load_centroids():
    with open(DATA / "raw" / "reference" / "world_countries_centroids.csv", encoding="utf-8", newline="") as f:
        return {row["COUNTRY"]: row for row in csv.DictReader(f)}


def load_fixes():
    with open(DATA / "reference" / "country_fixes.csv", encoding="utf-8", newline="") as f:
        return {row["census_name"]: row for row in csv.DictReader(f)}


def main():
    names = census_country_names()
    centroids = load_centroids()
    fixes = load_fixes()

    out, unmatched = [], []
    for name in sorted(names):
        fix = fixes.get(name)
        if name in centroids:                                  # 1. same name in both tables
            c = centroids[name]
            out.append((name, c["ISO"], c["latitude"], c["longitude"], "exact"))
        elif fix and fix["centroid_name"] in centroids:        # 2. known alias
            c = centroids[fix["centroid_name"]]
            out.append((name, c["ISO"], c["latitude"], c["longitude"], "alias"))
        elif fix and fix["lat"]:                               # 3. typed in by hand
            out.append((name, fix["iso"], fix["lat"], fix["lon"], "manual"))
        else:
            unmatched.append(name)

    with open(DATA / "reference" / "countries.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["census_name", "iso", "lat", "lon", "match"])
        for name, iso, lat, lon, how in out:
            w.writerow([name, iso, round(float(lat), 4), round(float(lon), 4), how])

    counts = {how: sum(1 for row in out if row[4] == how) for how in ("exact", "alias", "manual")}
    print(f"{len(names)} countries in the Census files -> {len(out)} written to data/reference/countries.csv")
    print(f"  exact: {counts['exact']}, alias: {counts['alias']}, manual: {counts['manual']}")
    if unmatched:
        print(f"  NOT MATCHED ({len(unmatched)}): add them to data/reference/country_fixes.csv")
        for name in unmatched:
            print(f"    - {name}")
        sys.exit(1)   # a non-zero exit code tells scripts and CI that something needs fixing


if __name__ == "__main__":
    main()
