-- Freight Data Observatory: PostgreSQL / PostGIS schema.
-- Applied by etl/load_database.py on every load (every statement is IF NOT EXISTS, so re-running is safe).
--
-- One FLOW is one month of trade between one Puerto Rico port (or the whole island, PR-ALL, for
-- U.S. mainland trade) and one partner, in one direction, by one mode. PORT and PARTNER are the
-- reference tables; SOURCE records which raw file each flow came from; INGESTION_RUN keeps the
-- quality report of every load.

CREATE EXTENSION IF NOT EXISTS postgis;

-------- port: Puerto Rico ports and airports, plus PR-ALL (the island as a whole) --------
CREATE TABLE IF NOT EXISTS port (
    port_id      TEXT PRIMARY KEY,                 -- e.g. PR-SJU-SEA, PR-PON, PR-ALL
    name         TEXT NOT NULL,
    census_name  TEXT,                             -- the name used in the Census files
    kind         TEXT NOT NULL,                    -- seaport | airport | island
    lat          DOUBLE PRECISION NOT NULL CHECK (lat BETWEEN -90 AND 90),
    lon          DOUBLE PRECISION NOT NULL CHECK (lon BETWEEN -180 AND 180),
    note         TEXT,
    geom         GEOMETRY(Point, 4326) GENERATED ALWAYS AS (ST_SetSRID(ST_MakePoint(lon, lat), 4326)) STORED
);

-------- partner: foreign countries and U.S. mainland customs districts --------
CREATE TABLE IF NOT EXISTS partner (
    partner_id   TEXT PRIMARY KEY,                 -- country ISO code (CN) or district (US-18)
    name         TEXT NOT NULL,
    type         TEXT NOT NULL CHECK (type IN ('country', 'us_district')),
    country_iso  TEXT NOT NULL,                    -- 'US' for every mainland district
    lat          DOUBLE PRECISION CHECK (lat BETWEEN -90 AND 90),     -- NULL: no map position
    lon          DOUBLE PRECISION CHECK (lon BETWEEN -180 AND 180),
    note         TEXT,
    geom         GEOMETRY(Point, 4326) GENERATED ALWAYS AS (
                     CASE WHEN lat IS NULL OR lon IS NULL THEN NULL
                          ELSE ST_SetSRID(ST_MakePoint(lon, lat), 4326) END) STORED
);

-------- source: the raw Census file behind each flow --------
CREATE TABLE IF NOT EXISTS source (
    source_file  TEXT PRIMARY KEY,                 -- e.g. port_imports_2023_2025.csv, POSHS10M2503.ZIP
    product      TEXT NOT NULL,                    -- USA Trade Online port level | Trade with U.S. Possessions
    scope        TEXT NOT NULL CHECK (scope IN ('international', 'domestic')),
    accessed_on  TEXT                              -- as written in the file header
);

-------- flow: the fact table every endpoint reads --------
CREATE TABLE IF NOT EXISTS flow (
    flow_id                  TEXT PRIMARY KEY,     -- direction-month-port-partner-mode
    scope                    TEXT NOT NULL CHECK (scope IN ('international', 'domestic')),
    direction                TEXT NOT NULL CHECK (direction IN ('import', 'export')),
    period                   CHAR(7) NOT NULL CHECK (period ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'),   -- ISO 8601 month
    port_id                  TEXT NOT NULL REFERENCES port (port_id),
    partner_id               TEXT NOT NULL REFERENCES partner (partner_id),
    partner_type             TEXT NOT NULL,
    country_iso              TEXT NOT NULL,
    mode                     TEXT NOT NULL CHECK (mode IN ('maritime', 'aerial', 'other')),
    weight_t                 NUMERIC(16, 3) CHECK (weight_t >= 0),         -- NULL: weight unknown
    value_usd                BIGINT NOT NULL CHECK (value_usd >= 0),
    containerized_weight_t   NUMERIC(16, 3) CHECK (containerized_weight_t >= 0),
    containerized_value_usd  BIGINT CHECK (containerized_value_usd >= 0),
    source_file              TEXT NOT NULL REFERENCES source (source_file)
);

-- The filters every endpoint accepts: period range, scope, mode, direction, port, partner.
CREATE INDEX IF NOT EXISTS flow_period_idx      ON flow (period);
CREATE INDEX IF NOT EXISTS flow_scope_mode_idx  ON flow (scope, mode, period);
CREATE INDEX IF NOT EXISTS flow_port_idx        ON flow (port_id, period);
CREATE INDEX IF NOT EXISTS flow_partner_idx     ON flow (partner_id, period);
CREATE INDEX IF NOT EXISTS port_geom_idx        ON port USING GIST (geom);
CREATE INDEX IF NOT EXISTS partner_geom_idx     ON partner USING GIST (geom);

-------- ingestion_run: the quality report of each load (shown in "Data sources and quality") --------
CREATE TABLE IF NOT EXISTS ingestion_run (
    run_id     SERIAL PRIMARY KEY,
    loaded_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    flows      INTEGER NOT NULL,
    report     JSONB NOT NULL
);
