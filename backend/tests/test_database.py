"""
The PostgreSQL data layer: the SQL is built safely, and the database gives exactly the numbers the
in-memory pipeline gives. The parity tests need a loaded database (docker compose up, or
python -m etl.load_database) and are skipped when DB_HOST is not set.
"""

import json
import os
import unittest
from unittest import mock

from app.dao.backends import GROUP_KEYS, MemoryBackend, PostgresBackend, get_backend, where_clause
from app.dao.freight_dao import FreightDAO
from app.dao.lanes_dao import LanesDAO
from app.filters import parse_filters
from app.store import DatabaseUnavailable


class SqlBuildingTests(unittest.TestCase):

    def test_filter_values_travel_as_parameters(self):
        f = parse_filters(scope="international", modes="maritime,aerial", start="2025-01", end="2025-06",
                          direction="import", port_id="PR-PON", partner="ES")
        sql, params = where_clause(f)
        self.assertNotIn("PR-PON", sql)
        self.assertNotIn("2025", sql)
        self.assertEqual(sql.count("%s"), len(params))
        self.assertEqual(params, [["maritime", "aerial"], "international", "import", "PR-PON", "ES", "2025-01", "2025-06"])

    def test_previous_period_overrides_the_months(self):
        sql, params = where_clause(parse_filters(start="2025-01", end="2025-12"), "2024-01", "2024-12")
        self.assertEqual(params[-2:], ["2024-01", "2024-12"])

    def test_only_known_columns_can_be_grouped(self):
        f = parse_filters()
        with self.assertRaises(ValueError):
            MemoryBackend().grouped(f, ["value_usd; DROP TABLE flow"])
        with self.assertRaises(ValueError):
            PostgresBackend().grouped(f, ["partner_id", "1=1"])
        self.assertIn("partner_id", GROUP_KEYS)

    def test_only_known_columns_can_be_sorted(self):
        with self.assertRaises(ValueError):
            PostgresBackend().page(parse_filters(), 10, 0, "-flow_id; --")

    def test_bad_store_name_or_missing_settings_is_a_clear_outage(self):
        with mock.patch.dict(os.environ, {"DATA_STORE": "mysql"}):
            with self.assertRaises(DatabaseUnavailable):
                get_backend()
        from app.db import connection_settings
        with mock.patch.dict(os.environ, {"DB_HOST": "", "DB_NAME": "", "DB_USER": "", "DB_PASSWORD": ""}):
            with self.assertRaises(DatabaseUnavailable) as ctx:
                connection_settings()
            self.assertIn("DB_HOST", str(ctx.exception))


def _close(test, a, b, path=""):
    """Equal, except tonnes rounded to 0.1 may differ by one step from summing in another order."""
    if isinstance(a, dict):
        test.assertEqual(a.keys(), b.keys(), path)
        for k in a:
            _close(test, a[k], b[k], f"{path}.{k}")
    elif isinstance(a, list):
        test.assertEqual(len(a), len(b), path)
        for i, (x, y) in enumerate(zip(a, b)):
            _close(test, x, y, f"{path}[{i}]")
    elif isinstance(a, float) or isinstance(b, float):
        test.assertAlmostEqual(a, b, delta=0.1 + 1e-9 * abs(a), msg=path)
    else:
        test.assertEqual(a, b, path)


@unittest.skipUnless(os.getenv("DB_HOST"), "needs a loaded PostgreSQL database (set DB_HOST etc. in .env)")
class PostgresMatchesMemoryTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.mem, cls.pg = FreightDAO(MemoryBackend()), FreightDAO(PostgresBackend())

    def test_every_flow_is_in_the_database(self):
        self.assertEqual(self.pg.store["flow_count"], self.mem.store["flow_count"])
        self.assertEqual(self.pg.store["months"], self.mem.store["months"])
        self.assertEqual(self.pg.store["ports"].keys(), self.mem.store["ports"].keys())

    def test_endpoints_return_the_same_numbers(self):
        norm = lambda x: json.loads(json.dumps(x, default=str))                       # noqa: E731
        for q in ({}, {"scope": "international", "start": "2025-01", "end": "2025-12"}, {"port_id": "PR-PON"},
                  {"partner": "US-18"}, {"modes": "aerial", "direction": "export"}):
            f = parse_filters(**q)
            for name in ("kpis", "by_mode", "by_scope", "period_over_period", "map_ports", "map_partners", "map_routes"):
                with self.subTest(filters=q, endpoint=name):
                    _close(self, norm(getattr(self.mem, name)(f)), norm(getattr(self.pg, name)(f)))
            with self.subTest(filters=q, endpoint="ranked, timeseries, flows"):
                _close(self, norm(self.mem.by_partner(f, 50, "value_usd")), norm(self.pg.by_partner(f, 50, "value_usd")))
                _close(self, norm(self.mem.timeseries(f, "quarter", "weight")), norm(self.pg.timeseries(f, "quarter", "weight")))
                _close(self, norm(self.mem.flows(f, 25, 25, "-weight_t")), norm(self.pg.flows(f, 25, 25, "-weight_t")))

    def test_sea_lanes_return_the_same_numbers(self):
        f = parse_filters(scope="international", start="2025-01", end="2025-12")
        _close(self, json.loads(json.dumps(LanesDAO(MemoryBackend()).map_lanes(f))),
               json.loads(json.dumps(LanesDAO(PostgresBackend()).map_lanes(f))))


if __name__ == "__main__":
    unittest.main()
