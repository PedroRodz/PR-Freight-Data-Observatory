"""
Load test for the API (proposal Objective 7: at least 20 concurrent users, 95% of responses under 500 ms).

Each simulated user behaves like someone using the dashboard: it opens the page (reference data),
then repeatedly changes filters, and every change refreshes the map, indicators, a comparison and
the insights, as the real interface does.

Run the service first, then (from the backend folder):

    pip install -r requirements-dev.txt
    locust -f loadtest/locustfile.py --headless -u 20 -r 5 -t 60s --host http://127.0.0.1:8000 --csv loadtest/results

The report is printed and written to loadtest/results_*.csv.
Worst case (no pause between clicks):  WAIT_MIN=0 WAIT_MAX=0.1 locust ...
"""

import os
import random

from locust import HttpUser, between, task

YEARS = [("2023-01", "2023-12"), ("2024-01", "2024-12"), ("2025-01", "2025-12"), ("2025-07", "2025-12")]
MODES = ["maritime", "aerial", "maritime,aerial", "maritime,aerial,other"]
DIRECTIONS = [None, "import", "export"]
PORTS = [None, None, "PR-PON", "PR-SJU-SEA", "PR-SJU-AIR", "PR-MAY"]


class DashboardUser(HttpUser):
    # people read between clicks. For a worst-case stress run set WAIT_MIN=0 WAIT_MAX=0.1
    wait_time = between(float(os.getenv("WAIT_MIN", "1")), float(os.getenv("WAIT_MAX", "3")))

    def on_start(self):
        for path in ("/api/v1/meta", "/api/v1/ports", "/api/v1/partners"):
            self.client.get(path, name=path)

    def filters(self):
        start, end = random.choice(YEARS)
        params = {"start": start, "end": end, "modes": random.choice(MODES)}
        if (d := random.choice(DIRECTIONS)):
            params["direction"] = d
        if (p := random.choice(PORTS)):
            params["port_id"] = p
        return params

    @task(6)
    def change_filters(self):
        """One filter change: every panel refreshes."""
        q = self.filters()
        for path in ("/api/v1/kpis", "/api/v1/map/ports", "/api/v1/map/partners", "/api/v1/map/lanes",
                     "/api/v1/map/routes", "/api/v1/comparisons/by-mode"):
            self.client.get(path, params=q, name=path)

    @task(2)
    def insights(self):
        self.client.get("/api/v1/insights", params=self.filters(), name="/api/v1/insights")

    @task(2)
    def comparisons(self):
        q = self.filters()
        for path in ("/api/v1/comparisons/by-port", "/api/v1/comparisons/by-partner", "/api/v1/comparisons/timeseries",
                     "/api/v1/comparisons/period-over-period"):
            self.client.get(path, params=q, name=path)

    @task(1)
    def browse_records(self):
        self.client.get("/api/v1/flows", params={**self.filters(), "limit": 25, "offset": random.choice([0, 25, 50])},
                        name="/api/v1/flows")
