"""
store.py — the data layer. Plays the role database_credentials.py played in QueryCrew:
every DAO calls get_store() to reach the data. Today that is the ingested Census files held
in memory; with PostgreSQL it would hand out a database connection instead.

Failure simulation (for testing the frontend's graceful degradation):
    FO_SIMULATE_FAIL=db            every data endpoint returns 503
    FO_SIMULATE_LATENCY_MS=800     adds artificial latency to every request
"""

import os
import time
from functools import lru_cache

from app.ingest import run_ingestion


class DatabaseUnavailable(Exception):
    pass


def simulated_failures():
    return {s.strip() for s in os.getenv("FO_SIMULATE_FAIL", "").split(",") if s.strip()}


@lru_cache(maxsize=1)
def _load():
    store = run_ingestion()      # {"ports", "partners", "countries", "flows", "report"}
    store["months"] = sorted({f["period"] for f in store["flows"]})
    store["coverage"] = store["report"]["coverage"]
    return store


def get_store():
    ms = int(os.getenv("FO_SIMULATE_LATENCY_MS", "0") or 0)
    if ms > 0:
        time.sleep(ms / 1000)
    if "db" in simulated_failures():
        raise DatabaseUnavailable("Simulated outage (FO_SIMULATE_FAIL=db)")
    return _load()
