# PR Freight Data Observatory

UPRM Capstone Project, Fall 2026, in collaboration with CETL.

**Team:** Pedro Rodriguez (data and backend), Giovanni Garcia (frontend and design), Alvin Gutierrez (analytics and QA)

A web dashboard of Puerto Rico's trade by sea and air, with foreign countries and with the U.S.
mainland, built on real U.S. Census Bureau data.

```
PR-Freight-Data-Observatory/
├── backend/
│   ├── app/                 FastAPI app: main.py → handler → dao
│   │   ├── census.py        reads the Census port-level "wide" CSV format (foreign trade)
│   │   ├── possessions.py   reads the Census possessions fixed-width files (U.S. mainland trade)
│   │   ├── ingest.py        raw files → clean monthly trade flows + data-quality report
│   │   ├── store.py         the ingested data held in memory (DATA_STORE=memory)
│   │   ├── db.py            PostgreSQL connection pool, from the .env settings
│   │   ├── filters.py       the shared filter contract
│   │   ├── dao/             KPIs, comparisons, map layers, sea lanes, records
│   │   │   └── backends.py  where the flows live: PostgreSQL (SQL GROUP BY) or memory
│   │   └── handler/         validation and error mapping
│   ├── sql/schema.sql       PostgreSQL/PostGIS tables: port, partner, source, flow, ingestion_run
│   ├── etl/load_database.py loads the Census files into PostgreSQL
│   ├── Dockerfile
│   ├── data/
│   │   ├── raw/census/      port-level downloads, exactly as Census provided them (never edited)
│   │   ├── raw/census_possessions/  monthly POSHS10M ZIP files, as Census provides them
│   │   ├── raw/reference/   country centroids (MIT licence, gavinr/world-countries-centroids)
│   │   ├── raw/searoute/    sea-lane network and world ports (Apache-2.0, searoute-py)
│   │   └── reference/       our own tables: ports.csv, us_districts.csv, country_fixes.csv, sea_lane_departures.csv,
│   │                        plus generated countries.csv and sea_lanes.json
│   ├── scripts/             explore_census.py, build_countries.py, build_sea_lanes.py
│   └── tests/
├── frontend/                React + Vite + MapLibre
├── docker-compose.yml       PostgreSQL/PostGIS + loader + API + web interface (one command)
├── .env                     database settings (local demo only, see below)
└── docs/
    ├── API_CONTRACT.md      the endpoints and response shapes
    └── SEA_LANES.md         how the modeled sea lanes are built
```

## Run it

You need **Docker Desktop**. For frontend development you also need **Node 22.12+**, and to run the
backend or tests outside Docker, **Python 3.10+**.

**1. Settings.** Nothing to do: `.env` in the project folder holds the database name, user,
password and port, and both Docker and the backend read it. If you change the password after the
first `docker compose up`, run `docker compose down -v` once: the database keeps the password it
was created with.

> `.env` is committed on purpose. The database only runs on each developer's laptop for the demo,
> and it holds public Census data. Before deploying anywhere real (Render, Heroku…), choose a new
> password, set it in the host's settings, and stop tracking the file: `git rm --cached .env`,
> then add `.env` to `.gitignore`.

**2. Start everything** (from the project folder)
```bash
docker compose up --build
```
This starts PostgreSQL with PostGIS, loads the Census files into it (`etl` prints the row counts and
an accounting check, then exits), starts the API, and then the web interface.
Open **http://localhost:8080**. API docs: http://127.0.0.1:8000/docs. `Ctrl+C` stops it; the data stays
in a Docker volume. Only Docker is needed for this.

**3. Frontend development (optional, needs Node)** with hot reload, in a second terminal:
```bash
docker compose up -d db etl api
cd frontend
npm install
npm run dev
```
Open http://localhost:5173. Vite forwards `/api/*` to port 8000.

### Running the backend outside Docker

For backend work with `--reload`, keep only the database in Docker and run the API yourself:
```bash
docker compose up -d db etl       # database + load, in the background
cd backend
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```
The backend reads `.env`: with `DATA_STORE=postgres` it uses the database at `localhost:5433`. With
`DATA_STORE=memory` it needs no database at all: it ingests the Census files into memory at
startup (a few seconds), which is how the prototype ran before the database.

To reload the database after adding Census files: `docker compose run --rm etl`, then
`docker compose restart api`. To look inside it, connect pgAdmin or `psql` to `localhost:5433`
with the `.env` credentials.

**Port 5433:** Docker's database is reached at `localhost:5433` (set by `DB_PORT` in `.env`), because
a PostgreSQL installed on the laptop usually holds 5432. If the tests fail with *password
authentication failed*, something else answered on that port: check with
`netstat -ano | findstr :5433` and pick a free port in `.env`.

## The data

| | Foreign trade (`scope=international`) | U.S. mainland trade (`scope=domestic`) |
|---|---|---|
| Source | Census, USA Trade Online, *Harmonized System, Port Level*, imports and exports | Census, *Trade with U.S. Possessions* (POSHS10M monthly files) |
| Puerto Rico side | 10 ports of entry | the island as a whole (the source has no port) |
| Partner side | 181 countries, drawn at their center point | mainland customs districts, drawn at their namesake city; low-value and mail shipments have no location |
| Months | Jan 2023 – Dec 2025 | Jan 2023 – Dec 2025 |
| Measures | value; vessel and air value and weight; containerized vessel value and weight | value; vessel and air value and weight |

- **One record = one flow:** one month of trade between Puerto Rico and one partner, in one
  direction, by one mode. See `docs/API_CONTRACT.md`.
- **Not covered:** trucking or any movement within Puerto Rico; individual shipments; commodity
  detail (both sources have it, but it's summed away for now).
- **The map** draws sea trade along modeled sea lanes and air and "other" trade as direct lines
  from a partner's location to a Puerto Rico port. Neither shows the route a ship or plane actually
  took: the data says who trades with whom, not how. Census assigns foreign imports to the country
  of origin and exports to the country of destination, which is not necessarily where the ship
  sailed from.

### Adding or refreshing data

**Foreign trade:** download from usatradeonline.census.gov with the same selections (Port Level,
imports or exports, All Commodities, Select All Individual Countries, the 10 PR ports but **not**
the "San Juan, PR" district, months, all 7 measures). Export as CSV. **Don't open or save it in
Excel**: the file has ~97,000 columns and Excel keeps only 16,384. Put it in
`backend/data/raw/census/`; the name must contain "import" or "export". Then run
`python -m scripts.build_countries` from `backend/` and fix any unmatched country in
`data/reference/country_fixes.csv`.

**U.S. mainland trade:** download the monthly ZIP files from
https://www.census.gov/foreign-trade/data/POSHS10M.html and put them, still zipped, in
`backend/data/raw/census_possessions/`. Each file holds ONE month (plus year-to-date totals, used
only as a check), so a year needs all 12 files, not just December's. A new mainland customs district needs a row in
`data/reference/us_districts.csv`; the "Data sources and quality" panel will flag it.

Then reload the database and restart the API (from the project folder):
```bash
docker compose run --rm etl       # reads backend/data straight from your folder; ends with "-> OK"
docker compose restart api        # the API reads the reference data once, at startup
```

### How the raw data is handled (ingestion policies)

- Foreign trade: annual total columns are only used to check the months (0 mismatches). Mainland
  trade: each file's year-to-date totals are checked against the months read (0 mismatches).
- Identical duplicate records are dropped (Census lists Yemen twice, giving 1 duplicate with data).
  Duplicates with different values keep the first and are reported.
- Containerized weight and value are part of vessel freight, not a separate mode.
- Value with no recorded weight is kept: it counts toward value but not weight.
- Value carried by neither vessel nor air is kept as mode "other", value only.
- Mainland trade is summed over all commodities by month and mainland customs district. Other U.S.
  territories in the same files (USVI, Guam…) are skipped.
- A previous-period comparison is only shown when every selected source covers it.

These are prototype defaults.

## Testing

```bash
cd backend && pip install -r requirements-dev.txt
python -m pytest tests                                       # 110 tests with the database running
python -m pytest tests --cov=app --cov-report=term-missing   # with coverage (96% with the database up)
ruff check .                                                 # lint
cd frontend && npm test                                      # 52 tests: Vitest + React Testing Library + axe-core
```
The backend tests run against whatever `DATA_STORE` says. With the database up and
`DATA_STORE=postgres`, every test checks the SQL results; `tests/test_database.py` also compares
each endpoint between PostgreSQL and memory, which must match. Without a database, set
`DATA_STORE=memory` and clear `DB_HOST` (107 tests run; the 3 database comparisons are skipped).

- **Ingestion fixture tests** write a tiny file in the exact Census layout, with one planted
  example of every problem (empty, annual, duplicate, conflict, unknown port, unknown country,
  bad time label, value without weight, other value, negative remainder, annual mismatch). They
  assert every counter exactly and check that every column is accounted for.
- **Mainland fixture tests** write tiny files in the exact Census fixed-width layout, with every
  problem planted (other territories, zero-month lines, duplicate, unknown district, malformed line,
  wrong year-to-date total), and assert every counter.
- **Real-data tests** recompute totals straight from the raw files, with no ingestion code involved,
  and require an exact match. Nothing lost, nothing double counted.
- **Arithmetic tests** recompute every KPI, comparison, map layer and time series by hand
  (Objectives 4 and 5).
- **Sea lane tests** check that every partner with sea trade has a route, that every route is one
  connected line from its departure port to the Puerto Rico port, and that each lane segment's
  value equals the sum of the partners using it, to the dollar.
- **Database tests** check that filter values reach PostgreSQL only as query parameters (never as
  SQL text), that only known columns can be grouped or sorted, and that the database returns the
  same numbers as the in-memory pipeline for every endpoint.
- **Smart agent tests** (`tests/test_insights.py`) feed hand-made flows to each rule (minimum volume,
  dollar ranking, mode shift, seasonality, concentration, partner groups) and recompute the headline and
  every partner mover from the raw flows. See `docs/INSIGHTS.md`.
- **HTTP tests** (`tests/test_http.py`) call every endpoint through the real FastAPI app: status codes,
  GeoJSON shape, pagination, CORS, the 400/404/422 error paths, and the 503s for a database outage and
  for the agent failing.
- **Reference-data and ingestion checks** (`tests/test_reference_checks.py`): port coordinates must fall
  inside a box around Puerto Rico (this catches swapped latitude and longitude), and a record whose
  containerized weight or value exceeds its vessel total is kept and flagged.
- **Frontend tests** cover filter/URL logic, formatting, KPI rendering, error and retry,
  filter controls, which modes go on sea lanes vs direct lines, the lane card, and an automated
  accessibility scan.

**Load test** (Locust, `backend/loadtest/locustfile.py`): simulated analysts changing filters, reading
insights and comparisons, and browsing records.
```bash
cd backend
locust -f loadtest/locustfile.py --headless -u 20 -r 5 -t 60s --host http://127.0.0.1:8000
WAIT_MIN=0.1 WAIT_MAX=0.5 locust -f loadtest/locustfile.py --headless -u 50 -r 10 -t 60s --host http://127.0.0.1:8000
```
Every API request opens a database connection from a pool of `DB_POOL_MAX` (default 10). With more
simultaneous requests than that, the extra ones get a `503`, so raise `DB_POOL_MAX` in `.env` for heavier use.

**Automated checks:** `.github/workflows/ci.yml` runs on every push to `main` and every pull request:
lint and tests in memory mode (coverage must stay above 70%), the same tests against a PostGIS
database, the frontend tests and build, and a start-up check of the compose stack.

**Simulating failures** (graceful degradation):
```bash
FO_SIMULATE_FAIL=db uvicorn app.main:app --port 8000           # every data endpoint returns 503
FO_SIMULATE_FAIL=agent uvicorn app.main:app --port 8000        # only /insights returns 503
docker compose stop db                                         # a real outage: the API answers 503 until it's back
FO_SIMULATE_LATENCY_MS=800 uvicorn app.main:app --port 8000    # slow network
```
On Windows PowerShell: `$env:FO_SIMULATE_FAIL="db"; uvicorn app.main:app --port 8000`.
In Command Prompt: `set FO_SIMULATE_FAIL=db` then run uvicorn.

**Objective 3 timer:** the header shows "Views updated in N ms", from a filter change until the
map, KPIs and active comparison have all refreshed. Measured at 450–600 ms in Chromium with sea lanes and direct lines both shown.

## Notes

- **Map:** MapLibre GL 6 (open-source Mapbox GL fork, no token). It draws in a web worker loaded
  from its own file: `FreightMap.jsx` imports that file with `?url` and passes it to
  `setWorkerUrl`, so the worker is found in `npm run build` too. `vite.config.js` also excludes
  MapLibre from dependency pre-bundling for `npm run dev`.
- **Production build:** `npm run build`, then `npm run preview` (http://localhost:4173) to try it.
  Both dev and preview forward `/api` to the backend on port 8000.
- **Sea lanes:** maritime trade is drawn along MODELED sea routes (shortest paths on a shared
  shipping-lane network), so routes going the same way merge into trunks; click a lane for its
  partners. Air and "other" trade is drawn as direct lines. The Transport mode checkboxes decide
  what is shown. Rebuilding the routes needs `pip install numpy`; the app doesn't. See
  `docs/SEA_LANES.md`.
- **Port coordinates** marked "approximate" in `data/reference/ports.csv` should be confirmed.
