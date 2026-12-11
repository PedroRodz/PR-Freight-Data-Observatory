/**
 * Small, hand-checkable API responses for component tests. Shapes match docs/API_CONTRACT.md.
 * mockFetch() routes requests by path and can force failures (e.g. a 503 from one endpoint).
 */
import { vi } from 'vitest';

const fc = (features) => ({ type: 'FeatureCollection', features });
const months = ['2024', '2025'].flatMap((y) => Array.from({ length: 12 }, (_, i) => `${y}-${String(i + 1).padStart(2, '0')}`));

export const FIXTURES = {
  '/api/v1/meta': {
    dataset: { name: 'USA Trade Online (test)', start: '2024-01', end: '2025-12', months, flows: 3, is_mock: false, accessed_on: ['October 27, 2026 2:01 PM'] },
    coverage: { international: { start: '2024-01', end: '2025-12', months: 24 }, domestic: { start: '2025-01', end: '2025-12', months: 12 } },
    scopes: [{ scope: 'international', name: 'Foreign countries' }, { scope: 'domestic', name: 'U.S. mainland' }],
    modes: [{ mode_id: 'maritime', name: 'Maritime' }, { mode_id: 'aerial', name: 'Aerial' }, { mode_id: 'other', name: 'Other' }],
    directions: ['import', 'export'],
  },
  '/api/v1/ports': [
    { port_id: 'PR-SJU-AIR', name: 'Luis Muñoz Marín Intl (SJU)', kind: 'airport', lat: 18.44, lon: -66.0, has_trade: true },
    { port_id: 'PR-PON', name: 'Ponce', kind: 'seaport', lat: 17.97, lon: -66.62, has_trade: true },
    { port_id: 'PR-JOB', name: 'Jobos', kind: 'seaport', lat: 17.95, lon: -66.21, has_trade: false },
    { port_id: 'PR-ALL', name: 'Puerto Rico (port not reported)', kind: 'island', lat: 18.22, lon: -66.45, has_trade: true },
  ],
  '/api/v1/partners': [
    { partner_id: 'US-18', name: 'Tampa, FL', type: 'us_district', country_iso: 'US', lat: 27.95, lon: -82.46 },
    { partner_id: 'CO', name: 'Colombia', type: 'country', country_iso: 'CO', lat: 4.19, lon: -72.64 },
    { partner_id: 'NL', name: 'Netherlands', type: 'country', country_iso: 'NL', lat: 52.1, lon: 5.3 },
  ],
  '/api/v1/meta/ingestion': {
    run_at: '2026-10-27T18:00:00+00:00', pipeline: 'test', flows: 3,
    coverage: { international: { start: '2024-01', end: '2025-12', months: 24 } },
    domestic: null,
    totals: {
      columns_read: 12, empty_skipped: 5, annual_totals_set_aside: 2, duplicates_removed: 1, conflicting_duplicates: 0,
      unknown_port: 0, unknown_country: 0, unknown_time_label: 0, monthly_records_used: 4, flows_missing_weight: 1,
      other_value_usd: 100, negative_remainder: 0, annual_check_mismatches: 0, flows_created: { maritime: 2, aerial: 1, other: 1 },
    },
    sources: [{ file: 'port_imports_2023_2025.csv', direction: 'import', accessed_on: 'October 27, 2026 2:01 PM', monthly_records_used: 4 }],
    reference: { ports: 3, countries: 2, countries_by_match: { exact: 2, alias: 0, manual: 0 } },
    problem_examples: [],
    policies: ['Annual total columns are not used as data; they are checked against the sum of their months.'],
  },
  '/api/v1/kpis': {
    filters: {},
    period: {
      current: { start: '2025-01', end: '2025-12', months: 12 },
      previous: { start: '2024-01', end: '2024-12', months: 12 },
      previous_has_data: true,
      previous_missing_scopes: [],
      current_partial_scopes: [],
    },
    coverage: { international: { start: '2024-01', end: '2025-12', months: 24 } },
    kpis: [
      { key: 'weight_t', label: 'Freight weight', unit: 't', description: 'd', value: 11380264.3, previous: 11402808.4, change_pct: -0.2 },
      { key: 'value_usd', label: 'Trade value', unit: 'USD', description: 'd', value: 34215578047, previous: 28513000000, change_pct: 20 },
      { key: 'value_per_t', label: 'Value per tonne', unit: 'USD/t', description: 'd', value: 2982.54, previous: 3641.55, change_pct: -18.1 },
      { key: 'partners', label: 'Trading partners', unit: 'count', description: 'd', value: 149, previous: 160, change_pct: -6.9 },
      { key: 'import_share_pct', label: 'Import share of weight', unit: '%', description: 'd', value: 93.0, previous: 92.5, change_pct: 0.5 },
      { key: 'containerized_share_pct', label: 'Containerized share', unit: '%', description: 'd', value: 29.4, previous: 35.2, change_pct: -16.5 },
    ],
  },
  '/api/v1/map/ports': fc([]),
  '/api/v1/map/partners': { ...fc([]), unmapped_value_usd: 0 },
  '/api/v1/map/routes': fc([]),
  '/api/v1/map/lanes': {
    ...fc([]),
    departures: fc([]),
    partner_segments: {},
    totals: { value_usd: 0, weight_t: 0, import_value_usd: 0, export_value_usd: 0, flows_missing_weight: 0 },
    not_drawn: { non_maritime_value_usd: 0, unrouted_value_usd: 0, unrouted_partners: [] },
    maritime_selected: true,
    modeled: true,
  },
  '/api/v1/map/lanes/20': {
    segment_id: 20,
    totals: { value_usd: 1000, weight_t: 50, import_value_usd: 600, export_value_usd: 400, flows_missing_weight: 0 },
    partners: [
      { partner_id: 'NL', name: 'Netherlands', partner_type: 'country', value_usd: 700, weight_t: 30, share_pct: 70, departure_port: 'Rotterdam', via_other_country: false, pr_ports: ['San Juan seaport'] },
      { partner_id: 'CH', name: 'Switzerland', partner_type: 'country', value_usd: 300, weight_t: 20, share_pct: 30, departure_port: 'Rotterdam', via_other_country: true, pr_ports: ['San Juan seaport'] },
    ],
    modeled: true,
  },
  '/api/v1/insights': {
    filters: {},
    period: { current: { start: '2025-01', end: '2025-12', months: 12 }, compared_with: { start: '2024-01', end: '2024-12' } },
    findings: [
      { kind: 'headline', text: 'Trade value in Jan 2025 to Dec 2025 was $1.2 billion, up 20.0% from $1.0 billion in the same months a year earlier (Jan 2024 to Dec 2024).', evidence: {} },
      { kind: 'partner_gainer', text: 'Trade with Colombia grew $200.0 million (up 25.0%), from $800.0 million to $1.0 billion.', evidence: { id: 'CO' } },
      { kind: 'seasonality', text: 'The busiest month was June 2025, 30.0% above the monthly average; the quietest was November 2025, 20.0% below.', evidence: {} },
      {
        kind: 'partner_groups',
        text: 'The 20 trading partners fall into 2 groups with similar trade profiles.',
        evidence: {
          groups: [
            { label: 'Group 1', text: 'Group 1: 12 partners, 70.0% of value, mostly sea, mostly imports, median $1,500 per tonne (for example Colombia, Brazil, Peru).' },
            { label: 'Group 2', text: 'Group 2: 8 partners, 30.0% of value, mostly air, mostly exports, median $90,000 per tonne (for example Ireland, Spain, Belgium).' },
          ],
        },
      },
    ],
    notes: [],
    groups_status: 'ok',
    disclaimer: 'These are statistical patterns in monthly Census data. They describe what changed, not why.',
  },
  '/api/v1/comparisons/by-mode': {
    comparison: 'by-mode',
    rows: [
      { mode: 'maritime', flows: 50, weight_t: 997, value_usd: 400, weight_share_pct: 99.7, value_share_pct: 40, value_per_t: 0.4 },
      { mode: 'aerial', flows: 40, weight_t: 3, value_usd: 590, weight_share_pct: 0.3, value_share_pct: 59, value_per_t: 196.7 },
      { mode: 'other', flows: 2, weight_t: null, value_usd: 10, weight_share_pct: null, value_share_pct: 1, value_per_t: null },
    ],
  },
  '/api/v1/flows': { total: 0, limit: 25, offset: 0, sort: '-value_usd', items: [] },
};

/** Replace global fetch. `fail` maps a path to an HTTP status to return instead of the fixture. */
export function mockFetch({ fail = {}, override = {} } = {}) {
  const data = { ...FIXTURES, ...override };
  const fn = vi.fn(async (url) => {
    const path = new URL(url, 'http://localhost').pathname;
    if (fail[path]) return new Response(JSON.stringify({ detail: `Simulated ${fail[path]}` }), { status: fail[path] });
    if (!(path in data)) return new Response(JSON.stringify({ detail: 'Not Found' }), { status: 404 });
    return new Response(JSON.stringify(data[path]), { status: 200, headers: { 'Content-Type': 'application/json' } });
  });
  globalThis.fetch = fn;
  return fn;
}
