"""
handler/freight.py — validation and error mapping, between main.py (routes) and the DAOs.
Same role as the handlers in QueryCrew: check the input, call the DAO, turn failures into
clear HTTP errors instead of unhandled 500s.
"""

from fastapi import HTTPException

from app.dao.freight_dao import SORTABLE, FreightDAO
from app.dao.insights_dao import InsightsDAO, InsightsUnavailable
from app.dao.lanes_dao import LanesDAO
from app.filters import parse_filters
from app.store import DatabaseUnavailable, SeaLanesMissing


def _dao(cls):
    try:
        return cls()
    except DatabaseUnavailable as e:
        raise HTTPException(503, f"Data store unavailable: {e}") from None
    except SeaLanesMissing as e:
        raise HTTPException(503, f"Sea lanes unavailable: {e}") from None


def _filters(dao, q):
    """Validate the shared filter parameters against the ports and countries we actually have."""
    return parse_filters(**q, known_ports=dao.store["ports"], known_partners=dao.store["partners"])


class FreightHandler:

    def meta(self):
        return _dao(FreightDAO).meta()

    def ports(self):
        return _dao(FreightDAO).ports()

    def partners(self):
        return _dao(FreightDAO).partners()

    def ingestion_report(self):
        return _dao(FreightDAO).ingestion_report()

    def map_ports(self, **q):
        dao = _dao(FreightDAO)
        return dao.map_ports(_filters(dao, q))

    def map_partners(self, **q):
        dao = _dao(FreightDAO)
        return dao.map_partners(_filters(dao, q))

    def map_routes(self, **q):
        dao = _dao(FreightDAO)
        return dao.map_routes(_filters(dao, q))

    def map_lanes(self, **q):
        dao = _dao(LanesDAO)
        return dao.map_lanes(_filters(dao, q))

    def lane_segment(self, segment_id, **q):
        dao = _dao(LanesDAO)
        res = dao.lane_segment(_filters(dao, q), segment_id)
        if res is None:
            raise HTTPException(404, f"Unknown sea lane segment: {segment_id}.")
        return res

    def insights(self, **q):
        """The smart agent. Isolated on purpose: any failure here is reported as a 503 for this endpoint only."""
        dao = _dao(FreightDAO)          # validates against the same reference data as every other endpoint
        f = _filters(dao, q)
        try:
            return InsightsDAO().insights(f)
        except InsightsUnavailable as e:
            raise HTTPException(503, f"Insights unavailable: {e}") from None
        except HTTPException:
            raise
        except Exception:               # noqa: BLE001  the agent must never take the API down
            raise HTTPException(503, "Insights are temporarily unavailable. The rest of the dashboard is not affected.") from None

    def kpis(self, **q):
        dao = _dao(FreightDAO)
        return dao.kpis(_filters(dao, q))

    def by_mode(self, **q):
        dao = _dao(FreightDAO)
        return dao.by_mode(_filters(dao, q))

    def by_scope(self, **q):
        dao = _dao(FreightDAO)
        return dao.by_scope(_filters(dao, q))

    def period_over_period(self, **q):
        dao = _dao(FreightDAO)
        return dao.period_over_period(_filters(dao, q))

    def by_port(self, limit, metric, **q):
        self._check_ranked(limit, metric)
        dao = _dao(FreightDAO)
        return dao.by_port(_filters(dao, q), limit, metric)

    def by_partner(self, limit, metric, **q):
        self._check_ranked(limit, metric)
        dao = _dao(FreightDAO)
        return dao.by_partner(_filters(dao, q), limit, metric)

    def timeseries(self, granularity, metric, **q):
        if granularity not in ("month", "quarter", "year"):
            raise HTTPException(400, "granularity must be month, quarter or year.")
        if metric not in ("weight", "value"):
            raise HTTPException(400, "metric must be weight or value.")
        dao = _dao(FreightDAO)
        return dao.timeseries(_filters(dao, q), granularity, metric)

    def flows(self, limit, offset, sort, **q):
        if not 1 <= limit <= 200:
            raise HTTPException(400, "limit must be between 1 and 200.")
        if offset < 0:
            raise HTTPException(400, "offset must be 0 or more.")
        if sort.lstrip("-") not in SORTABLE:
            raise HTTPException(400, f"sort must be one of {sorted(SORTABLE)}, optionally prefixed with '-'.")
        dao = _dao(FreightDAO)
        return dao.flows(_filters(dao, q), limit, offset, sort)

    @staticmethod
    def _check_ranked(limit, metric):
        if not 1 <= limit <= 50:
            raise HTTPException(400, "limit must be between 1 and 50.")
        if metric not in ("weight_t", "value_usd"):
            raise HTTPException(400, "metric must be weight_t or value_usd.")
