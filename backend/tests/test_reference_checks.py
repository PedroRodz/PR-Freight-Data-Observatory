"""
Reference-data and edge-case tests that complete the testing plan:
invalid coordinates, the containerized relationship, and the port-filter regression.
"""

import csv
import tempfile
import unittest
from pathlib import Path

from app.filters import parse_filters, resolve_period
from app.ingest import PR_BOUNDS, ReferenceDataError, check_coordinates, run_ingestion
from tests.census_fixture import write_census_csv, write_reference

PORT, COUNTRY = "Test Harbor, PR (Port)", "Colombia"


class CoordinateTests(unittest.TestCase):

    def test_valid_coordinates_pass(self):
        check_coordinates("ports", [("Ponce", 17.97, -66.62)], inside=PR_BOUNDS)
        check_coordinates("countries", [("Colombia", 4.19, -72.64), ("Fiji", -17.7, 178.0)])

    def test_no_position_is_allowed(self):
        check_coordinates("districts", [("Unspecified", None, None)])

    def test_out_of_range_latitude_is_rejected(self):
        with self.assertRaisesRegex(ReferenceDataError, r"Atlantis: \(95.0, 10.0\) is outside the valid range"):
            check_coordinates("countries", [("Atlantis", 95.0, 10.0)])

    def test_out_of_range_longitude_is_rejected(self):
        with self.assertRaises(ReferenceDataError):
            check_coordinates("countries", [("Atlantis", 10.0, -200.0)])

    def test_swapped_latitude_and_longitude_of_a_port_is_rejected(self):
        # (-66.1, 18.4) is a valid-looking point, so only the Puerto Rico box can catch the swap
        with self.assertRaisesRegex(ReferenceDataError, "swapped"):
            check_coordinates("ports", [("Test Harbor", -66.1, 18.4)], inside=PR_BOUNDS)

    def test_only_one_coordinate_set_is_rejected(self):
        with self.assertRaises(ReferenceDataError):
            check_coordinates("districts", [("Half", 40.0, None)])

    def test_every_bad_entry_is_listed_in_one_error(self):
        with self.assertRaises(ReferenceDataError) as ctx:
            check_coordinates("countries", [("A", 99, 0), ("B", 0, 999), ("C", 1, 1)])
        self.assertIn("A:", str(ctx.exception))
        self.assertIn("B:", str(ctx.exception))
        self.assertNotIn("C:", str(ctx.exception))

    def test_the_real_reference_tables_are_valid(self):
        run_ingestion()      # raises ReferenceDataError if any port, country or district is wrong

    def test_a_bad_port_stops_the_whole_ingestion(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "census").mkdir()
            write_reference(root)
            rows = list(csv.reader(open(root / "ports.csv", encoding="utf-8")))
            rows[1][4], rows[1][5] = rows[1][5], rows[1][4]         # swap lat and lon
            with open(root / "ports.csv", "w", encoding="utf-8", newline="") as f:
                csv.writer(f).writerows(rows)
            write_census_csv(root / "census" / "Port-level_Imports.csv",
                             [{"country": COUNTRY, "port": PORT, "time": "January 2025", "total_value_usd": 5,
                               "vessel_value_usd": 5, "vessel_weight_kg": 5}])
            with self.assertRaises(ReferenceDataError):
                run_ingestion(root / "census", root / "ports.csv", root / "countries.csv", possessions_dir=None)


class ContainerizedRelationshipTests(unittest.TestCase):

    def test_containerized_larger_than_vessel_is_flagged_and_kept(self):
        records = [
            {"country": COUNTRY, "port": PORT, "time": "January 2025", "total_value_usd": 500, "vessel_value_usd": 500,
             "vessel_weight_kg": 1000, "containerized_value_usd": 200, "containerized_weight_kg": 400},     # fine
            {"country": COUNTRY, "port": PORT, "time": "February 2025", "total_value_usd": 500, "vessel_value_usd": 500,
             "vessel_weight_kg": 1000, "containerized_value_usd": 200, "containerized_weight_kg": 2500},    # impossible
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "census").mkdir()
            write_reference(root)
            write_census_csv(root / "census" / "Port-level_Imports.csv", records)
            res = run_ingestion(root / "census", root / "ports.csv", root / "countries.csv", possessions_dir=None)
        self.assertEqual(res["report"]["totals"]["containerized_exceeds_vessel"], 1)
        self.assertEqual(len(res["flows"]), 2)                                     # kept, not dropped
        self.assertIn("containerized_exceeds_vessel", {p["reason"] for p in res["report"]["problem_examples"]})


class PortFilterPreviousPeriodTests(unittest.TestCase):
    """Regression: a single port selected hid the previous-period comparison because the mainland
    source (which has no earlier year) was asked about, although a single port cannot include it."""
    MONTHS = ["2023-01", "2025-12"]
    COV = {"international": {"start": "2023-01", "end": "2025-12"}, "domestic": {"start": "2025-01", "end": "2025-12"}}

    def period(self, **q):
        return resolve_period(parse_filters(start="2025-01", end="2025-12", **q), self.MONTHS, self.COV)

    def test_everything_selected_still_needs_both_sources(self):
        p = self.period()
        self.assertFalse(p["previous_has_data"])
        self.assertEqual(p["previous_missing_scopes"], ["domestic"])

    def test_a_single_seaport_only_needs_foreign_trade(self):
        self.assertTrue(self.period(port_id="PR-PON")["previous_has_data"])

    def test_a_foreign_partner_only_needs_foreign_trade(self):
        self.assertTrue(self.period(partner="CO")["previous_has_data"])

    def test_a_mainland_partner_or_the_island_wide_port_needs_the_mainland_source(self):
        self.assertFalse(self.period(partner="US-18")["previous_has_data"])
        self.assertFalse(self.period(port_id="PR-ALL")["previous_has_data"])

    def test_explicit_scope_still_wins(self):
        self.assertTrue(self.period(scope="international")["previous_has_data"])
        self.assertFalse(self.period(scope="domestic")["previous_has_data"])


if __name__ == "__main__":
    unittest.main()
