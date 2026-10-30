"""
possessions_fixture.py — builds lines in the exact fixed-width layout of the Census
'Trade with U.S. Possessions' files (record layout EA695), so tests can plant problems.
"""

NUMBER_NAMES = ["cards", "qy1", "qy2", "value", "air_val", "air_swt", "ves_val", "ves_swt"]


def pos_line(indicator="E", commodity="0101210000", cty="9030", dist="18", dist_name="TAMPA, FL",
             year="2025", month="01", mo=None, yr=None):
    """One record. mo / yr: dicts of number fields (missing = 0)."""
    mo, yr = mo or {}, yr or {}
    text = (indicator + commodity.ljust(10) + "TEST COMMODITY".ljust(50) + cty.ljust(4) + "TEST COUNTRY".ljust(35)
            + dist.ljust(2) + dist_name.ljust(35) + "NO ".ljust(3) + "   " + year + month)
    assert len(text) == 149
    numbers = "".join(f"{mo.get(n, 0):>12d}" for n in NUMBER_NAMES) + "".join(f"{yr.get(n, 0):>12d}" for n in NUMBER_NAMES)
    return text + numbers


def write_month(folder, year, month, lines):
    path = folder / f"poshs10m{year[2:]}{month}.txt"
    path.write_text("\r\n".join(lines) + "\r\n", encoding="latin-1")
    return path
