"""
census_fixture.py — writes small files in the exact USA Trade Online 'wide' layout, so tests can
plant specific problems and know exactly what ingestion should report.
"""

import csv

IMPORT_MEASURES = {
    "total_value_usd": "Customs Value (Gen) ($US) (Default Member)",
    "vessel_value_usd": "Vessel Customs Value (Gen) ($US)",
    "containerized_value_usd": "Customs Containerized Vessel Value (Gen) ($US)",
    "vessel_weight_kg": "Vessel SWT (Gen) (kg)",
    "containerized_weight_kg": "Containerized Vessel SWT (Gen) (kg)",
    "air_value_usd": "Air Customs Value (Gen) ($US)",
    "air_weight_kg": "Air SWT (Gen) (kg)",
}
EXPORT_MEASURES = {
    "total_value_usd": "Total Exports Value ($US) (Default Member)",
    "vessel_value_usd": "Vessel Total Exports Value ($US)",
    "containerized_value_usd": "Containerized Vessel Total Exports Value ($US)",
    "vessel_weight_kg": "Vessel Total Exports SWT (kg)",
    "containerized_weight_kg": "Containerized Vessel Total Exports SWT (kg)",
    "air_value_usd": "Air Total Exports Value ($US)",
    "air_weight_kg": "Air Total Exports SWT (kg)",
}


def write_census_csv(path, records, direction="import"):
    """records: list of dicts with country, port, time and any measure keys (missing measure = empty cell)."""
    names = IMPORT_MEASURES if direction == "import" else EXPORT_MEASURES
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(['Source: U.S. Census Bureau, "USA Trade Online" accessed on January 1, 2026 9:00 AM'])
        w.writerow(["Commodity"] + ["All Commodities"] * len(records))
        w.writerow(["Country"] + [r["country"] for r in records])
        w.writerow(["Port"] + [r["port"] for r in records])
        w.writerow(["Time"] + [r["time"] for r in records])
        w.writerow(["Measures"] + [""] * len(records))
        for key, label in names.items():
            w.writerow([label] + ["" if r.get(key) is None else str(r[key]) for r in records])


def write_reference(folder):
    """Tiny ports.csv and countries.csv for fixture tests."""
    with open(folder / "ports.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["census_name", "port_id", "name", "kind", "lat", "lon", "note"])
        w.writerow(["Test Harbor, PR (Port)", "PR-TST", "Test Harbor", "seaport", "18.4", "-66.1", ""])
    with open(folder / "countries.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["census_name", "iso", "lat", "lon", "match"])
        w.writerow(["Colombia", "CO", "4.19", "-72.64", "exact"])
