# PR Freight Data Observatory

UPRM Capstone Project, Fall 2026, in collaboration with CETL.

**Team:** Pedro Rodriguez (data and backend), Giovanni Garcia (frontend and design), Alvin Gutierrez (analytics and QA)

A web dashboard of Puerto Rico's trade by sea and air, with foreign countries and with the U.S.
mainland, built on real U.S. Census Bureau data.

```
freight-observatory-v2.2/
├── backend/
│   ├── app/                 FastAPI app: main.py → handler → dao (same layout as QueryCrew)
│   │   ├── census.py        reads the Census port-level "wide" CSV format (foreign trade)
│   │   ├── possessions.py   reads the Census possessions fixed-width files (U.S. mainland trade)
│   │   ├── ingest.py        raw files → clean monthly trade flows + data-quality report
│   │   ├── store.py         holds the ingested data (stand-in for a database)
│   │   ├── filters.py       the shared filter contract
│   │   ├── dao/             KPIs, comparisons, map layers, records
│   │   └── handler/         validation and error mapping
│   ├── data/
│   │   ├── raw/census/      port-level downloads, exactly as Census provided them (never edited)
│   │   ├── raw/census_possessions/  monthly POSHS10M ZIP files, as Census provides them
│   │   ├── raw/reference/   country centroids (MIT licence, gavinr/world-countries-centroids)
│   │   └── reference/       our own tables: ports.csv, us_districts.csv, country_fixes.csv, countries.csv (generated)
│   ├── scripts/             explore_census.py, build_countries.py
│   └── tests/
├── frontend/                React + Vite + MapLibre
└── docs/API_CONTRACT.md     the endpoints and response shapes
```

## Run it

You need Python 3.10+ and Node 22.12+.

**Backend** (terminal 1)
```bash
cd backend
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```
API docs: http://127.0.0.1:8000/docs. The Census files are ingested once at startup (a few seconds).

**Frontend** (terminal 2)
```bash
cd frontend
npm install
npm run dev
```
Open http://localhost:5173. Vite forwards `/api/*` to port 8000.

## The data

| | Foreign trade (`scope=international`) | U.S. mainland trade (`scope=domestic`) |
|---|---|---|
| Source | Census, USA Trade Online, *Harmonized System, Port Level*, imports and exports | Census, *Trade with U.S. Possessions* (POSHS10M monthly files) |
| Puerto Rico side | 10 ports of entry | the island as a whole (the source has no port) |
| Partner side | 181 countries, drawn at their center point | 40 mainland customs districts, drawn at their namesake city; low-value and mail shipments have no location |
| Months | Jan 2023 – Dec 2025 | Jan 2025 – Dec 2025 (download 2023–2024 to compare years) |
| Measures | value; vessel and air value and weight; containerized vessel value and weight | value; vessel and air value and weight |

- **One record = one flow:** one month of trade between Puerto Rico and one partner, in one
  direction, by one mode. See `docs/API_CONTRACT.md`.
- **Not covered:** trucking or any movement within Puerto Rico; individual shipments; commodity
  detail (both sources have it, but it's summed away for now).
- **The map** joins a partner's location to a Puerto Rico port. It shows who trades with whom, not
  the routes ships or planes took. Census assigns foreign imports to the country of origin and
  exports to the country of destination, which is not necessarily where the ship sailed from.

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
`backend/data/raw/census_possessions/`. A new mainland customs district needs a row in
`data/reference/us_districts.csv`; the "Data sources and quality" panel will flag it.

Restart the backend after adding files.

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

These are prototype defaults

## Testing

```bash
cd backend && python -m unittest discover -s tests -t .     # 34 tests (or: pytest tests)
cd frontend && npm test                                      # Vitest + React Testing Library + axe-core
```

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
- **Frontend tests** cover filter/URL logic, formatting, KPI rendering, error and retry,
  filter controls, and an automated accessibility scan.

**Simulating failures** (graceful degradation):
```bash
FO_SIMULATE_FAIL=db uvicorn app.main:app --port 8000           # every data endpoint returns 503
FO_SIMULATE_LATENCY_MS=800 uvicorn app.main:app --port 8000    # slow network
```
On Windows PowerShell: `$env:FO_SIMULATE_FAIL="db"; uvicorn app.main:app --port 8000`.
In Command Prompt: `set FO_SIMULATE_FAIL=db` then run uvicorn.

**Objective 3 timer:** the header shows "Views updated in N ms", from a filter change until the
map, KPIs and active comparison have all refreshed. Measured at 340–560 ms in Chromium.

## Notes

- **Map:** MapLibre GL 6 (open-source Mapbox GL fork, no token). `vite.config.js` excludes it from
  Vite's dependency pre-bundling so its web worker loads. A production build (`npm run build`) will
  need the worker file handled too; this is still to do.
- **Port coordinates** marked "approximate" in `data/reference/ports.csv` should be confirmed.
