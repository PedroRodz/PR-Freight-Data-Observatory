"""
store.py — the in-memory data store (DATA_STORE=memory): the Census files ingested once and held
in memory. The PostgreSQL store lives in db.py and dao/backends.py; the ETL loader also uses this
module's ingestion to fill the database, and the tests use it to recompute every number by hand.

Failure simulation (for testing the frontend's graceful degradation), for either store:
    FO_SIMULATE_FAIL=db            every data endpoint returns 503
    FO_SIMULATE_LATENCY_MS=800     adds artificial latency to every request
"""

import json
import os
from functools import lru_cache
from pathlib import Path

from app.ingest import run_ingestion


SEA_LANES_PATH = Path(__file__).resolve().parent.parent / "data" / "reference" / "sea_lanes.json"


class DatabaseUnavailable(Exception):
    pass


class SeaLanesMissing(Exception):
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
    """The ingested data. The simulated failures are applied by dao/backends.get_backend(), for both stores."""
    return _load()


@lru_cache(maxsize=1)
def get_sea_lanes():
    """Modeled sea routes (built by scripts/build_sea_lanes.py), plus a reverse index:
    which routes pass through each segment. Reference data, so it is not part of ingestion."""
    if not SEA_LANES_PATH.exists():
        raise SeaLanesMissing("data/reference/sea_lanes.json not found. Run: python -m scripts.build_sea_lanes")
    lanes = json.loads(SEA_LANES_PATH.read_text(encoding="utf-8"))
    lanes["segments"] = {s["id"]: s for s in lanes["segments"]}
    by_segment = {}
    for key, ids in lanes["routes"].items():
        for sid in ids:
            by_segment.setdefault(sid, []).append(key)
    lanes["routes_by_segment"] = by_segment
    return lanes
