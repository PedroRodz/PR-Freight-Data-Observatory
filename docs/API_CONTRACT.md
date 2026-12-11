# API contract (v1)

The agreement between the frontend and the backend: paths, parameters and response shapes.
The backend in `backend/app/` implements it from two U.S. Census Bureau sources: port-level
foreign trade (USA Trade Online) and Trade with U.S. Possessions (U.S. mainland ↔ Puerto Rico),
read either from PostgreSQL (`DATA_STORE=postgres`) or from memory (`DATA_STORE=memory`). Both
return identical responses; `tests/test_database.py` checks it.

If something needs to change, update this file, the backend, and `frontend/src/api/endpoints.js`
in the same pull request.

- Base path: `/api/v1`
- Format: JSON. Map responses are GeoJSON (RFC 7946, coordinates `[lon, lat]`).
- Months: `YYYY-MM`. Timestamps: ISO 8601 UTC.
- Weight: metric tonnes (`weight_t`). Value: US dollars (`value_usd`).
- Errors: `{"detail": "message a person can act on"}` with status `400` (bad input) or `503`
  (data store unavailable). Never an unhandled 500.

## The data model: flows

One **flow** is one month of trade between Puerto Rico (one port, or the island as a whole for
mainland trade) and one partner, in one direction, by one transport mode.

```json
{
  "flow_id": "import-2025-03-PR-PON-CO-maritime",
  "scope": "international",           // international (foreign country) | domestic (U.S. mainland)
  "direction": "import",              // import | export, from Puerto Rico's point of view
  "period": "2025-03",
  "port_id": "PR-PON",                // "PR-ALL" for mainland trade (the source has no Puerto Rico port)
  "partner_id": "CO",                 // country ISO code, or mainland customs district "US-18", or "US-UNSPEC"
  "partner_type": "country",          // country | us_district
  "country_iso": "CO",                // "US" for every mainland partner
  "mode": "maritime",                 // maritime (vessel) | aerial (air) | other (value only)
  "weight_t": 218499.259,             // null for 'other', or when Census recorded value but no weight
  "value_usd": 34340287,
  "containerized_weight_t": 0.0,      // international maritime only: the part of weight_t in containers; null otherwise
  "containerized_value_usd": 0
}
```

Reference data: **ports** (`port_id`, `name`, `kind` seaport|airport|island, `lat`, `lon`) and
**partners** (`partner_id`, `name`, `type` country|us_district, `country_iso`, `lat`, `lon`, `note`).
Countries are placed at their center point; mainland customs districts at their namesake city.
`US-UNSPEC` (low-value and mail shipments) has no position.

## Shared filter parameters

Every data endpoint accepts the same filters.

| Param | Example | Meaning |
|---|---|---|
| `scope` | `domestic` | `international` (foreign countries) or `domestic` (U.S. mainland). Default: both. |
| `modes` | `maritime,aerial` | Comma list of `maritime`, `aerial`, `other`. Default: all. |
| `start` | `2025-01` | First month, inclusive. Default: first month in the data. |
| `end` | `2025-12` | Last month, inclusive. Default: last month in the data. |
| `direction` | `import` | `import` or `export`. Default: both. |
| `port_id` | `PR-PON` | One Puerto Rico port. Unknown id → 400. |
| `partner` | `CO`, `US-18` | One partner. Unknown id → 400. |

**Previous period** (KPIs, period-over-period): the same number of months immediately before
`start`. All of 2025 → all of 2024. `previous_has_data` is true only if **every selected source**
covers the previous period; `previous_missing_scopes` lists those that don't. This stops a source
that starts later (mainland data from 2025) from showing up as fake growth.

**Coverage:** `GET /meta`, `/kpis`, `/comparisons/*` include `coverage`:
`{"international": {"start", "end", "months"}, "domestic": {...}}`.

## Endpoints

### Reference
| Path | Returns |
|---|---|
| `GET /health` | `{"status": "ok"}` |
| `GET /meta` | `{dataset: {name, start, end, months[], flows, is_mock, store, accessed_on[]}, coverage, scopes[], modes[], directions[]}` (`store`: `postgres` or `memory`) |
| `GET /ports` | `[{port_id, name, kind, lat, lon, note, has_trade}]` |
| `GET /partners` | `[{partner_id, name, type, country_iso, lat, lon, note}]` (partners with trade) |
| `GET /meta/ingestion` | Ingestion report: `flows`, `flows_by_scope`, `coverage`, `totals` and per-file `sources` for foreign trade, `domestic` (files, lines read, other territories skipped, zero-month lines, duplicates, unknown district, lines used, flows per mode, other value, unmapped value, year-to-date check mismatches), `reference`, `problem_examples`, `policies` |

### Map layers (filters apply)
| Path | Returns |
|---|---|
| `GET /map/ports` | Points. Properties: `kind:"port", id, name, port_kind, weight_t, value_usd, import_weight_t, export_weight_t, partners, modes[]` |
| `GET /map/partners` | Points. Properties: `kind:"partner", id, name, partner_type, weight_t, value_usd, import_weight_t, export_weight_t, ports`. Plus top-level `unmapped_value_usd`: value of partners with no position (not drawn). |
| `GET /map/routes` | Lines partner → port, one per (partner, port, mode). Properties: `partner_id, partner_name, partner_type, port_id, port_name, mode, scope, weight_t, value_usd, import_weight_t, export_weight_t` |
| `GET /map/lanes` | **Maritime only, modeled routes.** Sea lane segments as LineStrings; each segment is a piece of lane shared by the same set of partner routes. Properties: `segment_id, value_usd, weight_t, import_value_usd, export_value_usd, flows_missing_weight, partners` (count). Extra members: `departures` (Points at each partner's modeled departure port: `partner_id, name, partner_type, value_usd, weight_t, import_/export_value_usd, departure_port, departure_locode, via_other_country`), `partner_segments` (`{partner_id: [segment_id]}`, for highlighting one route), `totals`, `not_drawn` (`non_maritime_value_usd`, `unrouted_value_usd`, `unrouted_partners`), `maritime_selected`, `modeled: true`, `method`. Segments are sorted smallest first so big trunks draw on top. See `docs/SEA_LANES.md`. |
| `GET /map/lanes/{segment_id}` | The partners whose modeled route passes through one segment: `{segment_id, filters, totals, partners: [{partner_id, name, partner_type, value_usd, weight_t, import_/export_value_usd, share_pct, pr_ports, departure_port, via_other_country}], modeled: true}`, partners sorted by value. `404` for an unknown segment. |

### Insights (filters apply): the smart agent
`GET /insights` → `{filters, period: {current: {start, end, months}, compared_with: {start, end} | null}, findings: [{kind, text, evidence}], notes: [string], groups_status, method, disclaimer}`
- `kind`: `headline`, `mode_shift`, `partner_gainer`, `partner_decliner`, `port_gainer`, `port_decliner`, `concentration`, `seasonality`, `partner_groups`.
- `text` is a sentence built by a fixed template from the numbers in `evidence`, so every statement can be checked against the data.
- `partner_groups.evidence`: `{k, silhouette, agreement_with_hierarchical, partners, groups: [{label, partners, value_share_pct, mode_mix, direction_mix, median_value_per_t, examples, members, text}], stand_alone}`.
- `groups_status` is `ok` or the reason no groups are shown (too few partners, no clear groups, weak structure, a single partner selected).
- Comparison is always against the **same months one year earlier**. If only some sources have that year (for example, one source starting later than the other), the comparison covers the others and `notes` says so; if none does, `compared_with` is `null`.
- Results are cached per filter combination. `503` if the agent is unavailable (`FO_SIMULATE_FAIL=agent` simulates it); every other endpoint is unaffected. See `docs/INSIGHTS.md`.
- Reads through the same backend as every other endpoint, so PostgreSQL and memory give identical findings.

### KPIs (filters apply)
`GET /kpis` → `{filters, period: {current, previous, previous_has_data}, kpis: [{key, label, unit, description, value, previous, change_pct}]}`

| key | unit | definition |
|---|---|---|
| `weight_t` | t | Sum of weight (flows with unknown weight add nothing) |
| `value_usd` | USD | Sum of value, all modes |
| `value_per_t` | USD/t | Value ÷ weight, over flows that have a weight |
| `partners` | count | Distinct partner countries; the U.S. mainland counts as one |
| `import_share_pct` | % | Import weight ÷ (import + export weight) |
| `containerized_share_pct` | % | Containerized weight ÷ maritime weight, foreign trade only (mainland data has no containerized detail) |

### Comparisons (filters apply)
| Path | Extra params | Returns |
|---|---|---|
| `GET /comparisons/by-mode` | | `rows: [{mode, flows, weight_t, value_usd, weight_share_pct, value_share_pct, value_per_t}]` (always all 3 modes; `other` has `weight_t: null`) |
| `GET /comparisons/by-scope` | | `rows: [{scope, name, flows, weight_t, value_usd, import_/export_ weight_t and value_usd}]`, plus `coverage` |
| `GET /comparisons/period-over-period` | | `period`, `coverage`, `rows: [{mode, weight_t: {current, previous, change, change_pct}, value_usd: {...}}]` (previous null when not comparable) |
| `GET /comparisons/by-port` | `limit` 1–50 (10), `metric` `weight_t`\|`value_usd` | `total_rows`, `rows: [{id, name, kind, weight_t, value_usd, import_weight_t, export_weight_t, import_value_usd, export_value_usd, weight_by_mode{}, value_by_mode{}}]` |
| `GET /comparisons/by-partner` | same | same shape, `id` = partner_id, plus `name`, `partner_type` |
| `GET /comparisons/timeseries` | `granularity` month\|quarter\|year, `metric` weight\|value | `series: [{period, maritime, aerial, other}]`, empty periods included as 0 |

### Flow records (filters apply)
`GET /flows?limit=25&offset=0&sort=-value_usd` → `{total, limit, offset, sort, items: [flow + port_name + partner_name]}`
- `limit` 1–200, `offset` ≥ 0, `sort` ∈ `period`, `weight_t`, `value_usd` (prefix `-` for descending). Unknown weights sort last.

## The database

`backend/sql/schema.sql` (PostgreSQL 16 + PostGIS), loaded by `backend/etl/load_database.py`:

| Table | Rows | Holds |
|---|---|---|
| `port` | 11 | Puerto Rico ports and `PR-ALL`, with a PostGIS point |
| `partner` | 222 | countries and mainland customs districts, with a PostGIS point (NULL if unknown) |
| `source` | 38 | the raw Census file behind each flow |
| `flow` | 18,060 | the flow records above, plus `source_file` |
| `ingestion_run` | 1 per load | the ingestion report (JSONB) served by `/meta/ingestion` |

- Every endpoint is answered with `GROUP BY` queries on `flow`, filtered by a parameterized
  `WHERE` built from the shared filters (`app/dao/backends.py`). Indexes: `flow(period)`,
  `flow(scope, mode, period)`, `flow(port_id, period)`, `flow(partner_id, period)`.
- A database that can't be reached gives `503`, like the simulated outage.
- Flow records include `source_file` (also in memory mode).
