"""
main.py — Freight Data Observatory API.

Same layout as QueryCrew: main.py defines the routes -> handler validates -> DAO gets the data.
Data comes from U.S. Census Bureau files: USA Trade Online port-level trade and Trade with U.S.
Possessions. DATA_STORE (in .env or the environment) picks where the API reads them:
    postgres   the PostgreSQL/PostGIS database loaded by etl/load_database.py (what docker-compose runs)
    memory     the Census files ingested into memory at startup (default; no database needed)

Run (from the backend folder):
    pip install -r requirements.txt
    uvicorn app.main:app --reload --port 8000

Routes are plain `def`, so FastAPI runs them in its thread pool: a database call in one request
doesn't hold up the others.
Interactive docs: http://127.0.0.1:8000/docs
"""

import os
import threading

from fastapi import FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.dao.backends import get_backend
from app.handler.freight import FreightHandler
from app.store import DatabaseUnavailable

app = FastAPI(
    title="Freight Data Observatory API",
    version="0.2.0",
    description="Puerto Rico trade with foreign countries (port level) and with the U.S. mainland, by sea and air. "
                "Source: U.S. Census Bureau.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(","),
    allow_methods=["GET"],
    allow_headers=["*"],
)

freight = FreightHandler()


@app.exception_handler(DatabaseUnavailable)
def data_store_down(request: Request, exc: DatabaseUnavailable):
    """The database (or the simulated outage) failed mid-request: a clear 503, never a bare 500."""
    return JSONResponse(status_code=503, content={"detail": f"Data store unavailable: {exc}"})


# Warm up at startup, so the first visitor doesn't wait: the memory store ingests the Census files
# (~2 s); the PostgreSQL store reads its reference tables. DATA_STORE picks which (default: memory).
try:
    get_backend().reference()
except DatabaseUnavailable:
    pass   # database down or simulated outage: endpoints will report it with a clear 503

def _warm_insights():
    """Load scikit-learn and compute the default view in the background, so the first visitor
    to the insights panel does not wait for the imports. Failure here is harmless."""
    try:
        freight.insights(modes=None, start=None, end=None, direction=None, port_id=None, partner=None, scope=None)
    except Exception:       # noqa: BLE001
        pass


threading.Thread(target=_warm_insights, daemon=True).start()

# Shared filter parameters, accepted by every data endpoint
MODES_Q = Query(default=None, description="Comma list: maritime,aerial,other")
START_Q = Query(default=None, description="First month, YYYY-MM (inclusive)")
END_Q = Query(default=None, description="Last month, YYYY-MM (inclusive)")
DIR_Q = Query(default=None, description="import | export")
PORT_Q = Query(default=None, description="Puerto Rico port id, e.g. PR-PON")
PARTNER_Q = Query(default=None, description="Partner: country ISO code (e.g. CO) or U.S. mainland district (e.g. US-18)")
SCOPE_Q = Query(default=None, description="international (foreign countries) | domestic (U.S. mainland)")


# ──────────────────────────────────────────────────────────────────────
# REFERENCE / META
# ──────────────────────────────────────────────────────────────────────
@app.get("/api/v1/health")
def health():
    return {"status": "ok"}


@app.get("/api/v1/meta")
def meta():
    return freight.meta()


@app.get("/api/v1/ports")
def ports():
    return freight.ports()


@app.get("/api/v1/partners")
def partners():
    return freight.partners()


@app.get("/api/v1/meta/ingestion")
def ingestion_report():
    return freight.ingestion_report()


# ──────────────────────────────────────────────────────────────────────
# MAP LAYERS (GeoJSON)
# ──────────────────────────────────────────────────────────────────────
@app.get("/api/v1/map/ports")
def map_ports(modes: str | None = MODES_Q, start: str | None = START_Q, end: str | None = END_Q,
                    direction: str | None = DIR_Q, port_id: str | None = PORT_Q, partner: str | None = PARTNER_Q,
                    scope: str | None = SCOPE_Q):
    return freight.map_ports(modes=modes, start=start, end=end, direction=direction, port_id=port_id, partner=partner, scope=scope)


@app.get("/api/v1/map/partners")
def map_partners(modes: str | None = MODES_Q, start: str | None = START_Q, end: str | None = END_Q,
                        direction: str | None = DIR_Q, port_id: str | None = PORT_Q, partner: str | None = PARTNER_Q,
                    scope: str | None = SCOPE_Q):
    return freight.map_partners(modes=modes, start=start, end=end, direction=direction, port_id=port_id, partner=partner, scope=scope)


@app.get("/api/v1/map/routes")
def map_routes(modes: str | None = MODES_Q, start: str | None = START_Q, end: str | None = END_Q,
                     direction: str | None = DIR_Q, port_id: str | None = PORT_Q, partner: str | None = PARTNER_Q,
                    scope: str | None = SCOPE_Q):
    return freight.map_routes(modes=modes, start=start, end=end, direction=direction, port_id=port_id, partner=partner, scope=scope)


@app.get("/api/v1/map/lanes")
def map_lanes(modes: str | None = MODES_Q, start: str | None = START_Q, end: str | None = END_Q,
                    direction: str | None = DIR_Q, port_id: str | None = PORT_Q, partner: str | None = PARTNER_Q,
                    scope: str | None = SCOPE_Q):
    """Maritime trade along MODELED sea lanes (shortest paths on a shared network), merged into segments."""
    return freight.map_lanes(modes=modes, start=start, end=end, direction=direction, port_id=port_id, partner=partner, scope=scope)


@app.get("/api/v1/map/lanes/{segment_id}")
def lane_segment(segment_id: int, modes: str | None = MODES_Q, start: str | None = START_Q, end: str | None = END_Q,
                       direction: str | None = DIR_Q, port_id: str | None = PORT_Q, partner: str | None = PARTNER_Q,
                       scope: str | None = SCOPE_Q):
    """The partners whose modeled route passes through one sea lane segment."""
    return freight.lane_segment(segment_id, modes=modes, start=start, end=end, direction=direction,
                                port_id=port_id, partner=partner, scope=scope)


# ──────────────────────────────────────────────────────────────────────
# KPIs
# ──────────────────────────────────────────────────────────────────────
@app.get("/api/v1/kpis")
def kpis(modes: str | None = MODES_Q, start: str | None = START_Q, end: str | None = END_Q,
               direction: str | None = DIR_Q, port_id: str | None = PORT_Q, partner: str | None = PARTNER_Q,
                    scope: str | None = SCOPE_Q):
    return freight.kpis(modes=modes, start=start, end=end, direction=direction, port_id=port_id, partner=partner, scope=scope)


# ──────────────────────────────────────────────────────────────────────
# COMPARISONS
# ──────────────────────────────────────────────────────────────────────
@app.get("/api/v1/comparisons/by-mode")
def by_mode(modes: str | None = MODES_Q, start: str | None = START_Q, end: str | None = END_Q,
                  direction: str | None = DIR_Q, port_id: str | None = PORT_Q, partner: str | None = PARTNER_Q,
                    scope: str | None = SCOPE_Q):
    return freight.by_mode(modes=modes, start=start, end=end, direction=direction, port_id=port_id, partner=partner, scope=scope)


@app.get("/api/v1/comparisons/by-scope")
def by_scope(modes: str | None = MODES_Q, start: str | None = START_Q, end: str | None = END_Q,
                   direction: str | None = DIR_Q, port_id: str | None = PORT_Q, partner: str | None = PARTNER_Q,
                   scope: str | None = SCOPE_Q):
    return freight.by_scope(modes=modes, start=start, end=end, direction=direction, port_id=port_id, partner=partner, scope=scope)


@app.get("/api/v1/comparisons/period-over-period")
def period_over_period(modes: str | None = MODES_Q, start: str | None = START_Q, end: str | None = END_Q,
                             direction: str | None = DIR_Q, port_id: str | None = PORT_Q, partner: str | None = PARTNER_Q,
                    scope: str | None = SCOPE_Q):
    return freight.period_over_period(modes=modes, start=start, end=end, direction=direction, port_id=port_id, partner=partner, scope=scope)


@app.get("/api/v1/comparisons/by-port")
def by_port(limit: int = Query(default=10), metric: str = Query(default="weight_t"),
                  modes: str | None = MODES_Q, start: str | None = START_Q, end: str | None = END_Q,
                  direction: str | None = DIR_Q, port_id: str | None = PORT_Q, partner: str | None = PARTNER_Q,
                    scope: str | None = SCOPE_Q):
    return freight.by_port(limit, metric, modes=modes, start=start, end=end, direction=direction, port_id=port_id, partner=partner, scope=scope)


@app.get("/api/v1/comparisons/by-partner")
def by_partner(limit: int = Query(default=10), metric: str = Query(default="weight_t"),
                     modes: str | None = MODES_Q, start: str | None = START_Q, end: str | None = END_Q,
                     direction: str | None = DIR_Q, port_id: str | None = PORT_Q, partner: str | None = PARTNER_Q,
                    scope: str | None = SCOPE_Q):
    return freight.by_partner(limit, metric, modes=modes, start=start, end=end, direction=direction, port_id=port_id, partner=partner, scope=scope)


@app.get("/api/v1/comparisons/timeseries")
def timeseries(granularity: str = Query(default="month"), metric: str = Query(default="weight"),
                     modes: str | None = MODES_Q, start: str | None = START_Q, end: str | None = END_Q,
                     direction: str | None = DIR_Q, port_id: str | None = PORT_Q, partner: str | None = PARTNER_Q,
                    scope: str | None = SCOPE_Q):
    return freight.timeseries(granularity, metric, modes=modes, start=start, end=end, direction=direction,
                              port_id=port_id, partner=partner, scope=scope)


# ──────────────────────────────────────────────────────────────────────
# FLOW RECORDS (paginated table)
# ──────────────────────────────────────────────────────────────────────
@app.get("/api/v1/flows")
def flows(limit: int = Query(default=25), offset: int = Query(default=0), sort: str = Query(default="-period"),
                modes: str | None = MODES_Q, start: str | None = START_Q, end: str | None = END_Q,
                direction: str | None = DIR_Q, port_id: str | None = PORT_Q, partner: str | None = PARTNER_Q,
                    scope: str | None = SCOPE_Q):
    return freight.flows(limit, offset, sort, modes=modes, start=start, end=end, direction=direction,
                         port_id=port_id, partner=partner, scope=scope)


# ──────────────────────────────────────────────────────────────────────
# INSIGHTS (smart agent)
# ──────────────────────────────────────────────────────────────────────
@app.get("/api/v1/insights")
def insights(modes: str | None = MODES_Q, start: str | None = START_Q, end: str | None = END_Q,
             direction: str | None = DIR_Q, port_id: str | None = PORT_Q, partner: str | None = PARTNER_Q,
             scope: str | None = SCOPE_Q):
    """Statistical findings for the current filters: year-over-year movers, mode mix, partner groups."""
    return freight.insights(modes=modes, start=start, end=end, direction=direction, port_id=port_id,
                            partner=partner, scope=scope)
