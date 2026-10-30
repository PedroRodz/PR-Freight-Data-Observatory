"""
census.py — reading USA Trade Online "port-level" CSV downloads.

The download is 'wide': every COLUMN is one record and every ROW is one field
(Commodity, Country, Port, Time, then one row per measure). These helpers turn it into
ordinary records. Used by ingestion (app/ingest.py) and by the scripts in scripts/.
"""

import csv

DIMENSIONS = ("Commodity", "Country", "Port", "Time")

MONTHS = {name: i for i, name in enumerate(
    ["January", "February", "March", "April", "May", "June", "July",
     "August", "September", "October", "November", "December"], start=1)}


def read_census_wide(path):
    """Returns (source_line, records). Each record is a dict:
    {"Commodity": ..., "Country": ..., "Port": ..., "Time": ..., "<measure name>": "123", ...}
    """
    with open(path, encoding="utf-8", newline="") as f:
        rows = list(csv.reader(f))

    source_line = rows[0][0] if rows and rows[0] else ""
    fields = {}
    for row in rows[1:]:
        if not row:
            continue
        label, values = row[0], row[1:]
        if label == "Measures":          # empty separator row
            continue
        fields[label] = values

    missing = [d for d in DIMENSIONS if d not in fields]
    if missing:
        raise ValueError(f"{path}: not a Census port-level file (missing rows: {', '.join(missing)})")

    n_records = len(fields["Country"])
    return source_line, [{label: values[j] for label, values in fields.items()} for j in range(n_records)]


def measure_key(name):
    """Census measure name -> short key. Imports and exports name the same measure differently:
    'Vessel SWT (Gen) (kg)' and 'Vessel Total Exports SWT (kg)' both become 'vessel_weight_kg'."""
    n = name.lower()
    kind = "weight_kg" if "swt" in n else "value_usd"
    if "containerized" in n:          # BEFORE "vessel": containerized names also contain "vessel"
        mode = "containerized"
    elif "vessel" in n:
        mode = "vessel"
    elif "air" in n:
        mode = "air"
    else:
        mode = "total"
    return f"{mode}_{kind}"


def to_number(text):
    """'' = nothing recorded -> None. Otherwise a whole number written as text."""
    text = text.strip()
    if text == "":
        return None
    return int(float(text.replace(",", "")))   # tolerate "1,234" or "1234.0" if Census ever changes format


def parse_time(label):
    """'January 2025' -> ('month', '2025-01').  '2025' -> ('year', '2025').  Anything else -> ('unknown', label)."""
    label = label.strip()
    if label.isdigit() and len(label) == 4:
        return "year", label
    parts = label.split()
    if len(parts) == 2 and parts[0] in MONTHS and parts[1].isdigit():
        return "month", f"{parts[1]}-{MONTHS[parts[0]]:02d}"
    return "unknown", label


def accessed_on(source_line):
    """'Source: ... accessed on October 27, 2026 2:01 PM' -> 'October 27, 2026 2:01 PM' (or '')."""
    marker = "accessed on "
    return source_line.split(marker, 1)[1].strip() if marker in source_line else ""
