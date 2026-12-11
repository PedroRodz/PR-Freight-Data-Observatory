"""
HTTP-level tests: real requests through the FastAPI app (routing, query parsing, error mapping,
CORS), not just the Python functions behind it. Covers every endpoint in docs/API_CONTRACT.md.
"""

import os
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
Y25 = "start=2025-01&end=2025-12"

GET_OK = [
    "/api/v1/health", "/api/v1/meta", "/api/v1/ports", "/api/v1/partners", "/api/v1/meta/ingestion",
    f"/api/v1/map/ports?{Y25}", f"/api/v1/map/partners?{Y25}", f"/api/v1/map/routes?{Y25}", f"/api/v1/map/lanes?{Y25}",
    f"/api/v1/kpis?{Y25}", f"/api/v1/insights?{Y25}",
    f"/api/v1/comparisons/by-mode?{Y25}", f"/api/v1/comparisons/by-scope?{Y25}",
    f"/api/v1/comparisons/period-over-period?{Y25}", f"/api/v1/comparisons/by-port?{Y25}&limit=5",
    f"/api/v1/comparisons/by-partner?{Y25}&metric=value_usd", f"/api/v1/comparisons/timeseries?{Y25}&granularity=quarter",
    f"/api/v1/flows?{Y25}&limit=10&sort=-value_usd",
]


class EndpointTests(unittest.TestCase):

    def test_every_endpoint_answers_200_with_json(self):
        for path in GET_OK:
            with self.subTest(path=path):
                r = client.get(path)
                self.assertEqual(r.status_code, 200, r.text[:200])
                self.assertIn("application/json", r.headers["content-type"])

    def test_health(self):
        self.assertEqual(client.get("/api/v1/health").json(), {"status": "ok"})

    def test_map_layers_are_geojson_with_lon_lat_order(self):
        ports = client.get(f"/api/v1/map/ports?{Y25}").json()
        self.assertEqual(ports["type"], "FeatureCollection")
        lon, lat = ports["features"][0]["geometry"]["coordinates"]
        self.assertTrue(-68 <= lon <= -65 and 17.5 <= lat <= 18.7, "Puerto Rico port should be [lon, lat]")

    def test_kpi_response_matches_the_contract(self):
        d = client.get(f"/api/v1/kpis?{Y25}").json()
        self.assertEqual([k["key"] for k in d["kpis"]],
                         ["weight_t", "value_usd", "value_per_t", "partners", "import_share_pct", "containerized_share_pct"])
        self.assertIn("previous_has_data", d["period"])

    def test_flows_pagination(self):
        d = client.get(f"/api/v1/flows?{Y25}&limit=7&offset=3&sort=-value_usd").json()
        self.assertEqual((len(d["items"]), d["limit"], d["offset"]), (7, 7, 3))
        values = [x["value_usd"] for x in d["items"]]
        self.assertEqual(values, sorted(values, reverse=True))

    def test_insights_response_has_findings_notes_and_the_disclaimer(self):
        d = client.get(f"/api/v1/insights?{Y25}&scope=international").json()
        self.assertEqual(d["findings"][0]["kind"], "headline")
        self.assertIn("not why", d["disclaimer"])
        self.assertEqual(d["period"]["compared_with"], {"start": "2024-01", "end": "2024-12"})

    def test_port_filter_keeps_the_previous_period_comparison(self):
        """Regression: the comparison used to be hidden for a single port."""
        d = client.get(f"/api/v1/kpis?{Y25}&port_id=PR-PON").json()
        self.assertTrue(d["period"]["previous_has_data"])
        self.assertEqual(d["kpis"][0]["previous"] is not None, True)

    def test_cors_allows_the_dev_frontend(self):
        r = client.get("/api/v1/health", headers={"Origin": "http://localhost:5173"})
        self.assertEqual(r.headers.get("access-control-allow-origin"), "http://localhost:5173")


class ErrorTests(unittest.TestCase):

    def assert_error(self, path, status, text):
        r = client.get(path)
        self.assertEqual(r.status_code, status, path)
        self.assertIn(text, r.json()["detail"], path)

    def test_bad_filters_return_400_with_a_message_a_person_can_act_on(self):
        for endpoint in ("kpis", "map/ports", "insights", "comparisons/by-mode", "flows"):
            with self.subTest(endpoint=endpoint):
                self.assert_error(f"/api/v1/{endpoint}?start=2025-13", 400, "YYYY-MM")
                self.assert_error(f"/api/v1/{endpoint}?port_id=XX", 400, "Unknown port_id: XX")
                self.assert_error(f"/api/v1/{endpoint}?start=2025-06&end=2025-01", 400, "start must be on or before end")
                self.assert_error(f"/api/v1/{endpoint}?modes=boat", 400, "Unknown mode")
                self.assert_error(f"/api/v1/{endpoint}?direction=sideways", 400, "import or export")
                self.assert_error(f"/api/v1/{endpoint}?partner=ZZ", 400, "Unknown partner")
                self.assert_error(f"/api/v1/{endpoint}?scope=mars", 400, "international or domestic")

    def test_bad_extra_parameters(self):
        self.assert_error("/api/v1/flows?limit=0", 400, "limit")
        self.assert_error("/api/v1/flows?limit=201", 400, "limit")
        self.assert_error("/api/v1/flows?offset=-1", 400, "offset")
        self.assert_error("/api/v1/flows?sort=colour", 400, "sort must be one of")
        self.assert_error("/api/v1/comparisons/by-port?limit=51", 400, "limit")
        self.assert_error("/api/v1/comparisons/by-partner?metric=cost", 400, "metric")
        self.assert_error("/api/v1/comparisons/timeseries?granularity=week", 400, "granularity")

    def test_unknown_lane_segment_is_404(self):
        self.assert_error("/api/v1/map/lanes/99999999", 404, "Unknown sea lane segment")

    def test_a_non_number_lane_segment_is_rejected_by_the_framework(self):
        self.assertEqual(client.get("/api/v1/map/lanes/abc").status_code, 422)

    def test_errors_are_never_unhandled_500s(self):
        for path in ("/api/v1/kpis?start=abc", "/api/v1/flows?limit=abc", "/api/v1/insights?modes=,,"):
            self.assertLess(client.get(path).status_code, 500, path)


class GracefulDegradationTests(unittest.TestCase):
    """Proposal 5.4: failure of one part must not take down the rest."""

    def test_simulated_database_outage_is_a_clear_503_everywhere(self):
        with mock.patch.dict(os.environ, {"FO_SIMULATE_FAIL": "db"}):
            for path in (f"/api/v1/kpis?{Y25}", f"/api/v1/map/ports?{Y25}", f"/api/v1/insights?{Y25}", "/api/v1/meta"):
                with self.subTest(path=path):
                    r = client.get(path)
                    self.assertEqual(r.status_code, 503)
                    self.assertIn("Data store unavailable", r.json()["detail"])
            self.assertEqual(client.get("/api/v1/health").status_code, 200)       # the service itself is up

    def test_simulated_agent_failure_only_affects_insights(self):
        with mock.patch.dict(os.environ, {"FO_SIMULATE_FAIL": "agent"}):
            r = client.get(f"/api/v1/insights?{Y25}")
            self.assertEqual(r.status_code, 503)
            self.assertIn("Insights unavailable", r.json()["detail"])
            for path in (f"/api/v1/kpis?{Y25}", f"/api/v1/map/ports?{Y25}", f"/api/v1/comparisons/by-mode?{Y25}"):
                self.assertEqual(client.get(path).status_code, 200, path)

    def test_an_unexpected_agent_crash_is_a_503_not_a_500(self):
        with mock.patch("app.dao.insights_dao.insights.analyze", side_effect=RuntimeError("boom")):
            r = client.get("/api/v1/insights?start=2024-02&end=2024-09&modes=aerial")      # a combination not cached yet
            self.assertEqual(r.status_code, 503)
            self.assertIn("temporarily unavailable", r.json()["detail"])

    def test_simulated_latency_slows_but_does_not_break(self):
        with mock.patch.dict(os.environ, {"FO_SIMULATE_LATENCY_MS": "50"}):
            self.assertEqual(client.get("/api/v1/health").status_code, 200)
            self.assertEqual(client.get(f"/api/v1/kpis?{Y25}").status_code, 200)


if __name__ == "__main__":
    unittest.main()
