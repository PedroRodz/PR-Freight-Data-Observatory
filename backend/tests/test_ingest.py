"""
Ingestion tests.

1. FIXTURE tests: a tiny Census-format file with one planted example of every problem,
   so each counter in the report has an exact expected value (proposal feedback 6d).
2. REAL-DATA tests: the real downloads, cross-checked against totals recomputed straight
   from the raw files with no ingestion logic involved ("nothing was lost or double counted").

Run from the backend folder:  python -m unittest discover -s tests -t .
"""

import tempfile
import unittest
from collections import defaultdict
from pathlib import Path

from app.census import measure_key, parse_time, read_census_wide, to_number
from app.ingest import CENSUS_DIR, POSSESSIONS_DIR, direction_of, run_ingestion
from app.possessions import iter_files, parse_line
from tests.census_fixture import write_census_csv, write_reference
from tests.possessions_fixture import pos_line, write_month

PORT, COUNTRY = "Test Harbor, PR (Port)", "Colombia"

PLANTED = [
    # 1. empty column (most of a real file looks like this)
    {"country": COUNTRY, "port": PORT, "time": "May 2025"},
    # 2. a normal month: vessel + air + 100 of 'other' value
    {"country": COUNTRY, "port": PORT, "time": "January 2025", "total_value_usd": 900,
     "vessel_value_usd": 500, "vessel_weight_kg": 1000, "containerized_value_usd": 200, "containerized_weight_kg": 400,
     "air_value_usd": 300, "air_weight_kg": 10},
    # 3. identical duplicate of #2
    {"country": COUNTRY, "port": PORT, "time": "January 2025", "total_value_usd": 900,
     "vessel_value_usd": 500, "vessel_weight_kg": 1000, "containerized_value_usd": 200, "containerized_weight_kg": 400,
     "air_value_usd": 300, "air_weight_kg": 10},
    # 4. value with no weight
    {"country": COUNTRY, "port": PORT, "time": "February 2025", "total_value_usd": 50, "vessel_value_usd": 50},
    # 5 + 6. conflicting duplicates (same key, different numbers): first is kept
    {"country": COUNTRY, "port": PORT, "time": "March 2025", "total_value_usd": 70, "vessel_value_usd": 70, "vessel_weight_kg": 7000},
    {"country": COUNTRY, "port": PORT, "time": "March 2025", "total_value_usd": 99, "vessel_value_usd": 99, "vessel_weight_kg": 9900},
    # 7. vessel + air value larger than the total
    {"country": COUNTRY, "port": PORT, "time": "April 2025", "total_value_usd": 100,
     "vessel_value_usd": 80, "vessel_weight_kg": 800, "air_value_usd": 50, "air_weight_kg": 5},
    # 8. unknown port, 9. unknown country, 10. time label we don't understand
    {"country": COUNTRY, "port": "Nowhere, PR (Port)", "time": "January 2025", "total_value_usd": 5, "vessel_value_usd": 5, "vessel_weight_kg": 5},
    {"country": "Atlantis", "port": PORT, "time": "January 2025", "total_value_usd": 5, "vessel_value_usd": 5, "vessel_weight_kg": 5},
    {"country": COUNTRY, "port": PORT, "time": "Q1 2025", "total_value_usd": 5, "vessel_value_usd": 5, "vessel_weight_kg": 5},
    # 11. annual total that matches its months: 900 + 50 + 70 + 100 = 1120
    {"country": COUNTRY, "port": PORT, "time": "2025", "total_value_usd": 1120},
    # 12. annual total with NO months behind it -> mismatch
    {"country": COUNTRY, "port": PORT, "time": "2024", "total_value_usd": 999},
]


class FixtureIngestionTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        (root / "census").mkdir()
        write_reference(root)
        write_census_csv(root / "census" / "Harmonized_System_Port-level_Imports.csv", PLANTED, "import")
        result = run_ingestion(root / "census", root / "ports.csv", root / "countries.csv", possessions_dir=None)
        cls.flows, cls.report = result["flows"], result["report"]
        cls.src = cls.report["sources"][0]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_every_planted_problem_is_counted_exactly(self):
        s = self.src
        self.assertEqual(s["columns_read"], 12)
        self.assertEqual(s["empty_skipped"], 1)
        self.assertEqual(s["annual_totals_set_aside"], 2)
        self.assertEqual(s["duplicates_removed"], 1)
        self.assertEqual(s["conflicting_duplicates"], 1)
        self.assertEqual(s["unknown_port"], 1)
        self.assertEqual(s["unknown_country"], 1)
        self.assertEqual(s["unknown_time_label"], 1)
        self.assertEqual(s["monthly_records_used"], 4)          # Jan, Feb, Mar (first copy), Apr
        self.assertEqual(s["flows_missing_weight"], 1)
        self.assertEqual(s["negative_remainder"], 1)
        self.assertEqual(s["annual_check_mismatches"], 1)       # 2024 only; 2025 matches
        self.assertEqual(s["other_value_usd"], 100)
        self.assertEqual(s["accessed_on"], "January 1, 2026 9:00 AM")

    def test_every_column_is_accounted_for(self):
        s = self.src
        accounted = (s["empty_skipped"] + s["annual_totals_set_aside"] + s["duplicates_removed"] +
                     s["conflicting_duplicates"] + s["unknown_port"] + s["unknown_country"] +
                     s["unknown_time_label"] + s["monthly_records_used"])
        self.assertEqual(accounted, s["columns_read"])

    def test_one_month_splits_into_three_modes(self):
        jan = {f["mode"]: f for f in self.flows if f["period"] == "2025-01"}
        self.assertEqual(set(jan), {"maritime", "aerial", "other"})
        self.assertEqual(jan["maritime"]["weight_t"], 1.0)               # 1000 kg -> 1 t
        self.assertEqual(jan["maritime"]["containerized_weight_t"], 0.4)
        self.assertEqual(jan["maritime"]["containerized_value_usd"], 200)
        self.assertEqual(jan["aerial"]["weight_t"], 0.01)
        self.assertIsNone(jan["other"]["weight_t"])
        self.assertEqual(sum(f["value_usd"] for f in jan.values()), 900)  # value is conserved

    def test_value_without_weight_is_kept_with_unknown_weight(self):
        feb = [f for f in self.flows if f["period"] == "2025-02"]
        self.assertEqual(len(feb), 1)
        self.assertIsNone(feb[0]["weight_t"])
        self.assertEqual(feb[0]["value_usd"], 50)

    def test_conflicting_duplicate_keeps_the_first(self):
        mar = [f for f in self.flows if f["period"] == "2025-03"]
        self.assertEqual(mar[0]["weight_t"], 7.0)

    def test_problems_have_examples_for_the_report(self):
        reasons = {p["reason"] for p in self.report["problem_examples"]}
        self.assertTrue({"duplicate", "conflicting_duplicate", "unknown_port", "unknown_country",
                         "unknown_time_label", "missing_weight", "negative_remainder", "annual_check_mismatch"} <= reasons)


class CensusHelperTests(unittest.TestCase):

    def test_measure_names_from_both_files_map_to_the_same_keys(self):
        self.assertEqual(measure_key("Vessel SWT (Gen) (kg)"), "vessel_weight_kg")
        self.assertEqual(measure_key("Vessel Total Exports SWT (kg)"), "vessel_weight_kg")
        self.assertEqual(measure_key("Containerized Vessel Total Exports SWT (kg)"), "containerized_weight_kg")
        self.assertEqual(measure_key("Customs Value (Gen) ($US) (Default Member)"), "total_value_usd")
        self.assertEqual(measure_key("Air Total Exports Value ($US)"), "air_value_usd")

    def test_time_labels(self):
        self.assertEqual(parse_time("January 2025"), ("month", "2025-01"))
        self.assertEqual(parse_time("December 2023"), ("month", "2023-12"))
        self.assertEqual(parse_time("2025"), ("year", "2025"))
        self.assertEqual(parse_time("2026 through August")[0], "unknown")

    def test_numbers(self):
        self.assertIsNone(to_number(""))
        self.assertEqual(to_number("1297256"), 1297256)
        self.assertEqual(to_number("1,234"), 1234)

    def test_direction_from_file_name(self):
        self.assertEqual(direction_of("Harmonized_System_Port-level_Imports.csv", ""), "import")
        self.assertEqual(direction_of("port_exports_2023_2025.csv", ""), "export")
        with self.assertRaises(ValueError):
            direction_of("trade.csv", "")


class RealDataTests(unittest.TestCase):
    """The real downloads. Expected totals are recomputed from the raw files independently."""

    @classmethod
    def setUpClass(cls):
        result = run_ingestion()
        cls.ports, cls.partners, cls.report = result["ports"], result["partners"], result["report"]
        cls.flows = [f for f in result["flows"] if f["scope"] == "international"]

    def test_nothing_unexplained(self):
        t = self.report["totals"]
        self.assertEqual(t["unknown_port"], 0)
        self.assertEqual(t["unknown_country"], 0)
        self.assertEqual(t["unknown_time_label"], 0)
        self.assertEqual(t["conflicting_duplicates"], 0)
        self.assertEqual(t["negative_remainder"], 0)
        self.assertEqual(t["annual_check_mismatches"], 0)       # after de-duplication, every year adds up

    def test_the_duplicated_yemen_column_is_removed(self):
        self.assertEqual(self.report["totals"]["duplicates_removed"], 1)

    def test_weight_and_value_match_the_raw_files(self):
        for path in sorted(Path(CENSUS_DIR).glob("*.csv")):
            direction = direction_of(path, "")
            _, records = read_census_wide(path)
            raw_w, raw_v, seen = defaultdict(int), defaultdict(int), set()
            for r in records:
                kind, period = parse_time(r["Time"])
                key = (r["Country"], r["Port"], period)
                if kind != "month" or key in seen:
                    continue
                seen.add(key)
                m = {measure_key(k): to_number(v) for k, v in r.items() if k not in ("Commodity", "Country", "Port", "Time")}
                raw_w[period[:4]] += (m["vessel_weight_kg"] or 0) + (m["air_weight_kg"] or 0)
                raw_v[period[:4]] += m["total_value_usd"] or 0
            for year in raw_w:
                fl = [f for f in self.flows if f["direction"] == direction and f["period"].startswith(year)]
                self.assertAlmostEqual(sum(f["weight_t"] or 0 for f in fl), raw_w[year] / 1000, places=2, msg=f"{path.name} {year}")
                self.assertEqual(sum(f["value_usd"] for f in fl), raw_v[year], msg=f"{path.name} {year}")

    def test_flows_are_well_formed(self):
        ids = [f["flow_id"] for f in self.flows]
        self.assertEqual(len(ids), len(set(ids)))
        for f in self.flows:
            self.assertIn(f["mode"], ("maritime", "aerial", "other"))
            self.assertIn(f["direction"], ("import", "export"))
            self.assertIn(f["port_id"], self.ports)
            self.assertIn(f["partner_id"], self.partners)
            self.assertRegex(f["period"], r"^20\d\d-(0[1-9]|1[0-2])$")
            self.assertGreaterEqual(f["value_usd"], 0)
            if f["mode"] == "other":
                self.assertIsNone(f["weight_t"])
            if f["mode"] == "maritime" and f["weight_t"]:
                self.assertLessEqual(f["containerized_weight_t"], f["weight_t"])


DISTRICTS_CSV = """district_code,partner_id,name,lat,lon,note
18,US-18,"Tampa, FL",27.95,-82.46,
20,US-20,"New Orleans, LA",29.95,-90.07,
70,US-UNSPEC,U.S. mainland (district not given),,,
"""


class PossessionsFixtureTests(unittest.TestCase):
    """U.S. mainland <-> Puerto Rico files with one planted example of every problem."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        (root / "census").mkdir()
        (root / "poss").mkdir()
        write_reference(root)
        (root / "us_districts.csv").write_text(DISTRICTS_CSV, encoding="utf-8")
        # one tiny foreign record so the port-level part has something to read
        write_census_csv(root / "census" / "x_Imports.csv", [{"country": "Colombia", "port": "Test Harbor, PR (Port)",
                         "time": "January 2025", "total_value_usd": 1, "vessel_value_usd": 1, "vessel_weight_kg": 1}])
        jan = [
            # mainland -> PR by sea, 2 commodities through Tampa (they get summed)
            pos_line("E", "1111111111", "9030", "18", mo={"value": 1000, "ves_val": 900, "ves_swt": 5000},
                     yr={"value": 1000, "ves_val": 900, "ves_swt": 5000}),
            pos_line("E", "2222222222", "9030", "18", mo={"value": 500, "air_val": 500, "air_swt": 20},
                     yr={"value": 500, "air_val": 500, "air_swt": 20}),
            # PR -> mainland by air through New Orleans
            pos_line("I", "3333333333", "9000", "20", mo={"value": 7000, "air_val": 7000, "air_swt": 3},
                     yr={"value": 7000, "air_val": 7000, "air_swt": 3}),
            # exact duplicate line
            pos_line("I", "3333333333", "9000", "20", mo={"value": 7000, "air_val": 7000, "air_swt": 3},
                     yr={"value": 7000, "air_val": 7000, "air_swt": 3}),
            # Virgin Islands: not Puerto Rico
            pos_line("E", "4444444444", "9110", "18", mo={"value": 50, "ves_val": 50, "ves_swt": 10}),
            # low-value shipments: counted, not mapped
            pos_line("E", "5555555555", "9030", "70", mo={"value": 80}, yr={"value": 80}),
            # district we don't know
            pos_line("E", "6666666666", "9030", "99", "NOWHERE", mo={"value": 5, "ves_val": 5, "ves_swt": 5}),
            # malformed: cut short
            pos_line("E")[:200],
        ]
        feb = [
            # nothing new in February for this commodity: kept only for its year-to-date figures
            pos_line("E", "1111111111", "9030", "18", month="02", yr={"value": 1000, "ves_val": 900, "ves_swt": 5000}),
            pos_line("E", "2222222222", "9030", "18", month="02", yr={"value": 500, "air_val": 500, "air_swt": 20}),
            pos_line("I", "3333333333", "9000", "20", month="02", yr={"value": 7000, "air_val": 7000, "air_swt": 3}),
            pos_line("E", "5555555555", "9030", "70", month="02", yr={"value": 80}),
            # a new February shipment whose year-to-date figure is WRONG (should be 300): planted mismatch
            pos_line("E", "7777777777", "9030", "20", month="02", mo={"value": 300, "ves_val": 300, "ves_swt": 1000},
                     yr={"value": 999, "ves_val": 300, "ves_swt": 1000}),
        ]
        write_month(root / "poss", "2025", "01", jan)
        write_month(root / "poss", "2025", "02", feb)
        result = run_ingestion(root / "census", root / "ports.csv", root / "countries.csv",
                               possessions_dir=root / "poss", districts_path=root / "us_districts.csv")
        cls.result = result
        cls.flows = [f for f in result["flows"] if f["scope"] == "domestic"]
        cls.s = result["report"]["domestic"]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_every_planted_problem_is_counted_exactly(self):
        s = self.s
        self.assertEqual(s["files"], 2)
        self.assertEqual(s["lines_read"], 13)
        self.assertEqual(s["malformed_lines"], 1)
        self.assertEqual(s["other_possessions_skipped"], 1)
        self.assertEqual(s["zero_month_skipped"], 4)
        self.assertEqual(s["duplicate_lines"], 1)
        self.assertEqual(s["unknown_district"], 1)
        self.assertEqual(s["lines_used"], 5)
        self.assertEqual(s["ytd_check_mismatches"], 1)
        self.assertEqual(s["unmapped_value_usd"], 80)
        self.assertEqual(s["months"], ["2025-01", "2025-02"])

    def test_directions_and_modes(self):
        jan = {(f["direction"], f["partner_id"], f["mode"]): f for f in self.flows if f["period"] == "2025-01"}
        sea = jan[("import", "US-18", "maritime")]
        self.assertEqual((sea["weight_t"], sea["value_usd"]), (5.0, 900))
        self.assertEqual(jan[("import", "US-18", "other")]["value_usd"], 100)        # 1000 - 900
        self.assertEqual(jan[("import", "US-18", "aerial")]["weight_t"], 0.02)
        self.assertEqual(jan[("export", "US-20", "aerial")]["value_usd"], 7000)      # duplicate not added twice
        self.assertEqual(jan[("import", "US-UNSPEC", "other")]["value_usd"], 80)
        for f in self.flows:
            self.assertEqual(f["port_id"], "PR-ALL")
            self.assertEqual(f["country_iso"], "US")
            self.assertIsNone(f["containerized_weight_t"])

    def test_coverage_is_reported_per_scope(self):
        cov = self.result["report"]["coverage"]
        self.assertEqual(cov["domestic"], {"start": "2025-01", "end": "2025-02", "months": 2})
        self.assertEqual(cov["international"]["start"], "2025-01")

    def test_reads_zip_files_like_census_downloads(self):
        names = [n for n, _ in iter_files(POSSESSIONS_DIR)]
        self.assertTrue(all(n.upper().endswith(".ZIP") for n in names))


class PossessionsRealDataTests(unittest.TestCase):

    def test_domestic_totals_match_the_raw_lines(self):
        expected = defaultdict(int)
        for _, lines in iter_files(POSSESSIONS_DIR):
            for line in lines:
                if not line.strip():
                    continue
                r = parse_line(line)
                d = {("E", "9030"): "import", ("I", "9000"): "export"}.get((r["indicator"], r["cty_code"]))
                if d:
                    expected[d] += r["value_mo"]
        flows = [f for f in run_ingestion()["flows"] if f["scope"] == "domestic"]
        for d, v in expected.items():
            self.assertEqual(sum(f["value_usd"] for f in flows if f["direction"] == d), v, d)

    def test_year_to_date_check_passes(self):
        rep = run_ingestion()["report"]["domestic"]
        self.assertEqual(rep["ytd_check_mismatches"], 0)
        self.assertEqual(rep["unknown_district"], 0)
        self.assertEqual(rep["malformed_lines"], 0)


if __name__ == "__main__":
    unittest.main()
