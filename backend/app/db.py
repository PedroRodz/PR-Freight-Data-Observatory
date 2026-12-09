"""
db.py — the PostgreSQL connection, the role database_credentials.py played in QueryCrew.

Credentials come from environment variables, usually loaded from a .env file:

    DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD     (required)
    DB_SSLMODE      disable | prefer | require            (default: prefer; a hosted database needs require)

Connections come from a small pool, so a request doesn't pay to open a new connection every time.
"""

import os
import threading
from contextlib import contextmanager

import psycopg2
import psycopg2.extras
import psycopg2.pool
from dotenv import load_dotenv

from app.store import DatabaseUnavailable

load_dotenv()

_pool = None
_lock = threading.Lock()


def connection_settings():
    missing = [k for k in ("DB_HOST", "DB_NAME", "DB_USER", "DB_PASSWORD") if not os.getenv(k)]
    if missing:
        raise DatabaseUnavailable(f"Database settings missing: {', '.join(missing)}. They belong in .env in the project folder.")
    return {
        "host": os.getenv("DB_HOST"),
        "port": os.getenv("DB_PORT", "5432"),
        "dbname": os.getenv("DB_NAME"),
        "user": os.getenv("DB_USER"),
        "password": os.getenv("DB_PASSWORD"),
        "sslmode": os.getenv("DB_SSLMODE", "prefer"),
        "connect_timeout": 5,
    }


def connecting_to_database():
    """One plain connection (used by the ETL loader, like QueryCrew's helper of the same name)."""
    try:
        return psycopg2.connect(**connection_settings())
    except psycopg2.OperationalError as e:
        raise DatabaseUnavailable(f"Cannot connect to PostgreSQL: {str(e).strip()}") from e


def _get_pool():
    global _pool
    with _lock:
        if _pool is None:
            try:
                _pool = psycopg2.pool.ThreadedConnectionPool(1, int(os.getenv("DB_POOL_MAX", "10")), **connection_settings())
            except psycopg2.OperationalError as e:
                raise DatabaseUnavailable(f"Cannot connect to PostgreSQL: {str(e).strip()}") from e
        return _pool


@contextmanager
def cursor():
    """A dict cursor on a pooled connection. Read-only use: the API never writes."""
    pool = _get_pool()
    try:
        conn = pool.getconn()
    except psycopg2.Error as e:
        raise DatabaseUnavailable(f"No database connection available: {str(e).strip()}") from e
    broken = False
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            yield cur
        conn.rollback()                 # end the read transaction; nothing to commit
    except (psycopg2.OperationalError, psycopg2.InterfaceError) as e:
        broken = True
        raise DatabaseUnavailable(f"Lost the database connection: {str(e).strip()}") from e
    finally:
        pool.putconn(conn, close=broken)


def query(sql, params=None):
    with cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()
