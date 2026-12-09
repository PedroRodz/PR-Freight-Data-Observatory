"""
load_database.py — ETL: Census files -> PostgreSQL. Same pattern as QueryCrew's ETL scripts:
connect with the .env credentials, INSERT the rows, commit, print what was loaded.

    Extract    the raw Census files in data/raw (unchanged downloads)
    Transform  the existing ingestion pipeline (app/ingest.py): validated monthly flows,
               plus the ingestion report that accounts for every input record
    Load       sql/schema.sql, then ports, partners, sources and flows, in ONE transaction

Run from the backend folder (or let docker-compose run it):
    python -m etl.load_database

Re-running is safe: the schema is IF NOT EXISTS, reference rows are upserted, and the flows are
replaced as a whole inside the transaction, so a failed load leaves the previous data untouched.
"""

import json
import sys
import time
from collections import Counter
from pathlib import Path

import psycopg2
from psycopg2.extras import Json, execute_values

from app.db import connecting_to_database
from app.ingest import run_ingestion
from app.store import DatabaseUnavailable

SCHEMA = Path(__file__).resolve().parent.parent / "sql" / "schema.sql"

PRODUCTS = {
    "international": "USA Trade Online: port-level imports and exports (HS)",
    "domestic": "Trade with U.S. Possessions (POSHS10M)",
}

FLOW_COLUMNS = ("flow_id", "scope", "direction", "period", "port_id", "partner_id", "partner_type", "country_iso",
                "mode", "weight_t", "value_usd", "containerized_weight_t", "containerized_value_usd", "source_file")


def connect_with_retry(attempts=10, wait_s=3):
    """The database container can take a few seconds to accept connections after it starts."""
    for i in range(1, attempts + 1):
        try:
            return connecting_to_database()
        except DatabaseUnavailable as e:
            if i == attempts:
                raise
            print(f"Waiting for the database ({i}/{attempts}): {e}")
            time.sleep(wait_s)


def load(conn, store):
    flows, report = store["flows"], store["report"]
    cursor = conn.cursor()

    # schema
    cursor.execute(SCHEMA.read_text(encoding="utf-8"))
    print("schema applied")

    # port
    execute_values(cursor, """
        INSERT INTO port (port_id, name, census_name, kind, lat, lon, note) VALUES %s
        ON CONFLICT (port_id) DO UPDATE SET name = EXCLUDED.name, census_name = EXCLUDED.census_name,
            kind = EXCLUDED.kind, lat = EXCLUDED.lat, lon = EXCLUDED.lon, note = EXCLUDED.note
    """, [(p["port_id"], p["name"], p.get("census_name"), p["kind"], p["lat"], p["lon"], p.get("note"))
          for p in store["ports"].values()])
    print(f"port loaded: {len(store['ports'])}")

    # partner
    execute_values(cursor, """
        INSERT INTO partner (partner_id, name, type, country_iso, lat, lon, note) VALUES %s
        ON CONFLICT (partner_id) DO UPDATE SET name = EXCLUDED.name, type = EXCLUDED.type,
            country_iso = EXCLUDED.country_iso, lat = EXCLUDED.lat, lon = EXCLUDED.lon, note = EXCLUDED.note
    """, [(p["partner_id"], p["name"], p["type"], p["country_iso"], p["lat"], p["lon"], p.get("note"))
          for p in store["partners"].values()])
    print(f"partner loaded: {len(store['partners'])}")

    # source: one row per raw file that produced flows
    accessed = {s["file"]: s["accessed_on"] for s in report["sources"]}
    files = sorted({(fl["source_file"], fl["scope"]) for fl in flows})
    execute_values(cursor, """
        INSERT INTO source (source_file, product, scope, accessed_on) VALUES %s
        ON CONFLICT (source_file) DO UPDATE SET product = EXCLUDED.product, scope = EXCLUDED.scope,
            accessed_on = EXCLUDED.accessed_on
    """, [(name, PRODUCTS[scope], scope, accessed.get(name)) for name, scope in files])
    print(f"source loaded: {len(files)}")

    # flow: replaced as a whole, so flows that disappeared from a corrected file don't linger
    cursor.execute("DELETE FROM flow")
    execute_values(cursor, f"INSERT INTO flow ({', '.join(FLOW_COLUMNS)}) VALUES %s",
                   [tuple(fl[c] for c in FLOW_COLUMNS) for fl in flows], page_size=2000)
    cursor.execute("DELETE FROM source WHERE source_file NOT IN (SELECT DISTINCT source_file FROM flow)")
    print(f"flow loaded: {len(flows)}")

    # ingestion_run: the quality report the dashboard shows
    cursor.execute("INSERT INTO ingestion_run (flows, report) VALUES (%s, %s)",
                   (len(flows), Json(json.loads(json.dumps(report, default=str)))))
    print("ingestion report saved")
    cursor.close()


def verify(conn, store):
    """Accounting check: what is in the database must equal what the pipeline produced."""
    flows = store["flows"]
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) AS n, COALESCE(SUM(value_usd), 0) AS value, COALESCE(SUM(weight_t), 0) AS weight FROM flow")
    n, value, weight = cursor.fetchone()
    expected = (len(flows), sum(fl["value_usd"] for fl in flows), sum(fl["weight_t"] or 0 for fl in flows))
    cursor.execute("SELECT scope, COUNT(*) FROM flow GROUP BY scope ORDER BY scope")
    by_scope = dict(cursor.fetchall())
    counts = {}
    for table in ("port", "partner", "source", "flow", "ingestion_run"):
        cursor.execute(f"SELECT COUNT(*) FROM {table}")
        counts[table] = cursor.fetchone()[0]
    cursor.close()

    print("\n| Table | Row Count |\n|------|------|")
    for table, c in counts.items():
        print(f"| {table} | {c} |")
    print(f"\nflows by scope: {by_scope}  (pipeline: {dict(Counter(fl['scope'] for fl in flows))})")

    ok = n == expected[0] and int(value) == expected[1] and abs(float(weight) - expected[2]) < 0.01
    print(f"accounting: database {n} flows, ${int(value):,}, {float(weight):,.3f} t  |  "
          f"pipeline {expected[0]} flows, ${expected[1]:,}, {expected[2]:,.3f} t  ->  {'OK' if ok else 'MISMATCH'}")
    return ok


def main():
    t0 = time.time()
    store = run_ingestion()
    print(f"ingestion: {len(store['flows'])} flows from the raw Census files in {time.time() - t0:.1f} s")

    conn = connect_with_retry()
    try:
        load(conn, store)
        conn.commit()
    except psycopg2.Error as e:
        conn.rollback()
        print(f"LOAD FAILED, nothing was changed: {e}")
        conn.close()
        return 1

    ok = verify(conn, store)
    conn.close()
    print(f"\ndone in {time.time() - t0:.1f} s")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
