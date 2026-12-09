"""
backends.py — where the flows live. Every DAO asks a backend for the same two things:

    grouped(f, keys)   sums of the filtered flows, grouped by some of their columns
    page(f, ...)       one sorted page of raw flow records, for the records table

Two backends implement them, so the DAOs, the API and the tests don't care which one runs:

    PostgresBackend    SQL GROUP BY queries on the `flow` table           DATA_STORE=postgres
    MemoryBackend      the same sums in Python, on the ingested files       DATA_STORE=memory (default)

The memory backend needs no database, so the test suite and a quick local run work without one;
the Postgres backend is what docker-compose runs. Both must return identical numbers, and the
test suite checks that by running against either (see README, "Running the tests").
"""

import os
import time
from collections import defaultdict
from functools import lru_cache

from dotenv import load_dotenv

from app.filters import apply_filters
from app.store import DatabaseUnavailable, get_store, simulated_failures

load_dotenv()      # DATA_STORE and the DB_* settings may come from a .env file

# Columns a caller may group by. Anything else is refused, so no outside text ever reaches the SQL.
GROUP_KEYS = ("scope", "direction", "period", "port_id", "partner_id", "country_iso", "mode")
SORTABLE = {"period", "weight_t", "value_usd"}

# What each group row carries, besides its keys:
#   n                   number of flows
#   value_usd           total value (USD)
#   weight_t            total weight of the flows whose weight is known (tonnes)
#   weighed_value_usd   value of those same flows (for value per tonne)
#   missing_weight      number of flows with unknown weight
#   cont_weight_t       containerized weight, where it is reported
#   cont_base_weight_t  total weight of the flows that report a containerized part


def data_store():
    return (os.getenv("DATA_STORE") or "memory").strip().lower()


def get_backend():
    """The backend chosen by DATA_STORE. Raises DatabaseUnavailable if the data can't be reached."""
    ms = int(os.getenv("FO_SIMULATE_LATENCY_MS", "0") or 0)
    if ms > 0:
        time.sleep(ms / 1000)
    if "db" in simulated_failures():
        raise DatabaseUnavailable("Simulated outage (FO_SIMULATE_FAIL=db)")
    if data_store() == "postgres":
        return PostgresBackend()
    if data_store() != "memory":
        raise DatabaseUnavailable(f"DATA_STORE must be memory or postgres, not {data_store()!r}.")
    return MemoryBackend()


def _check_keys(keys):
    bad = [k for k in keys if k not in GROUP_KEYS]
    if bad:
        raise ValueError(f"cannot group by {bad}")


# ──────────────────────────────────────────────────────────────────────
# Memory
# ──────────────────────────────────────────────────────────────────────
class MemoryBackend:
    name = "memory"

    def __init__(self):
        self.store = get_store()

    def reference(self):
        s = self.store
        return {"ports": s["ports"], "partners": s["partners"], "months": s["months"],
                "coverage": s["coverage"], "report": s["report"], "flow_count": len(s["flows"])}

    def grouped(self, f, keys, start=None, end=None):
        _check_keys(keys)
        groups = defaultdict(lambda: {"n": 0, "value_usd": 0, "weight_t": 0.0, "weighed_value_usd": 0,
                                      "missing_weight": 0, "cont_weight_t": 0.0, "cont_base_weight_t": 0.0})
        for fl in apply_filters(self.store["flows"], f, start, end):
            g = groups[tuple(fl[k] for k in keys)]
            g["n"] += 1
            g["value_usd"] += fl["value_usd"]
            if fl["weight_t"] is None:
                g["missing_weight"] += 1
            else:
                g["weight_t"] += fl["weight_t"]
                g["weighed_value_usd"] += fl["value_usd"]
                if fl["containerized_weight_t"] is not None:
                    g["cont_weight_t"] += fl["containerized_weight_t"]
                    g["cont_base_weight_t"] += fl["weight_t"]
        return [{**dict(zip(keys, k)), **v} for k, v in groups.items()]

    def page(self, f, limit, offset, sort):
        rows = apply_filters(self.store["flows"], f)
        key, desc = sort.lstrip("-"), sort.startswith("-")
        # Unknown (None) weights always go last, whichever direction we sort; flow_id breaks ties,
        # exactly like the SQL: ORDER BY key DESC NULLS LAST, flow_id DESC
        known = sorted((r for r in rows if r[key] is not None), key=lambda r: (r[key], r["flow_id"]), reverse=desc)
        unknown = sorted((r for r in rows if r[key] is None), key=lambda r: r["flow_id"], reverse=desc)
        rows = known + unknown
        return len(rows), rows[offset:offset + limit]


# ──────────────────────────────────────────────────────────────────────
# PostgreSQL
# ──────────────────────────────────────────────────────────────────────
FLOW_COLUMNS = ("flow_id", "scope", "direction", "period", "port_id", "partner_id", "partner_type", "country_iso",
                "mode", "weight_t", "value_usd", "containerized_weight_t", "containerized_value_usd", "source_file")


def where_clause(f, start=None, end=None):
    """The filters as a parameterized WHERE clause. Values travel as parameters, never as SQL text."""
    lo = start if start is not None else f.start
    hi = end if end is not None else f.end
    parts, params = ["mode = ANY(%s)"], [list(f.modes)]
    for column, value in (("scope", f.scope), ("direction", f.direction), ("port_id", f.port_id),
                          ("partner_id", f.partner)):
        if value is not None:
            parts.append(f"{column} = %s")
            params.append(value)
    if lo is not None:
        parts.append("period >= %s")
        params.append(lo)
    if hi is not None:
        parts.append("period <= %s")
        params.append(hi)
    return " AND ".join(parts), params


GROUPED_SQL = """
SELECT {keys}
       COUNT(*)                                                                      AS n,
       COALESCE(SUM(value_usd), 0)                                                    AS value_usd,
       COALESCE(SUM(weight_t), 0)                                                     AS weight_t,
       COALESCE(SUM(value_usd) FILTER (WHERE weight_t IS NOT NULL), 0)                AS weighed_value_usd,
       COUNT(*) FILTER (WHERE weight_t IS NULL)                                       AS missing_weight,
       COALESCE(SUM(containerized_weight_t)
                FILTER (WHERE weight_t IS NOT NULL AND containerized_weight_t IS NOT NULL), 0) AS cont_weight_t,
       COALESCE(SUM(weight_t) FILTER (WHERE containerized_weight_t IS NOT NULL), 0)  AS cont_base_weight_t
FROM flow
WHERE {where}
{group_by}
"""


def _num(row):
    """psycopg2 returns NUMERIC sums as Decimal: money back to int, tonnes to float."""
    for k in ("n", "value_usd", "weighed_value_usd", "missing_weight"):
        row[k] = int(row[k])
    for k in ("weight_t", "cont_weight_t", "cont_base_weight_t"):
        row[k] = float(row[k])
    return row


def _flow(row):
    row["weight_t"] = None if row["weight_t"] is None else float(row["weight_t"])
    row["containerized_weight_t"] = None if row["containerized_weight_t"] is None else float(row["containerized_weight_t"])
    row["value_usd"] = int(row["value_usd"])
    if row["containerized_value_usd"] is not None:
        row["containerized_value_usd"] = int(row["containerized_value_usd"])
    return row


@lru_cache(maxsize=1)
def _pg_reference():
    """Reference data: small, read once per process. Restart the API after reloading the database."""
    from app.db import query
    runs = query("SELECT report FROM ingestion_run ORDER BY run_id DESC LIMIT 1")
    if not runs:
        raise DatabaseUnavailable("The database is empty. Load it first: python -m etl.load_database")
    ports = {r["port_id"]: dict(r) for r in query(
        "SELECT port_id, census_name, name, kind, lat, lon, note FROM port ORDER BY port_id")}
    partners = {r["partner_id"]: dict(r) for r in query(
        "SELECT partner_id, name, type, country_iso, lat, lon, note FROM partner ORDER BY partner_id")}
    months = [r["period"] for r in query("SELECT DISTINCT period FROM flow ORDER BY period")]
    flow_count = query("SELECT COUNT(*) AS n FROM flow")[0]["n"]
    report = runs[0]["report"]
    return {"ports": ports, "partners": partners, "months": months, "coverage": report["coverage"],
            "report": report, "flow_count": flow_count}


class PostgresBackend:
    name = "postgres"

    def reference(self):
        return _pg_reference()

    def grouped(self, f, keys, start=None, end=None):
        from app.db import query
        _check_keys(keys)
        where, params = where_clause(f, start, end)
        sql = GROUPED_SQL.format(keys="".join(f"{k}, " for k in keys), where=where,
                                 group_by=f"GROUP BY {', '.join(keys)}" if keys else "")
        rows = [_num(dict(r)) for r in query(sql, params)]
        # Without GROUP BY, SQL still returns one row of zeros when nothing matches; Python returns none.
        return [r for r in rows if r["n"] > 0]

    def page(self, f, limit, offset, sort):
        from app.db import query
        key, desc = sort.lstrip("-"), sort.startswith("-")
        if key not in SORTABLE:
            raise ValueError(f"cannot sort by {key}")
        order = "DESC" if desc else "ASC"
        where, params = where_clause(f)
        total = query(f"SELECT COUNT(*) AS n FROM flow WHERE {where}", params)[0]["n"]
        rows = query(f"SELECT {', '.join(FLOW_COLUMNS)} FROM flow WHERE {where} "
                     f"ORDER BY {key} {order} NULLS LAST, flow_id {order} LIMIT %s OFFSET %s",
                     params + [limit, offset])
        return total, [_flow(dict(r)) for r in rows]
