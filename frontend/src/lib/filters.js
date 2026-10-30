/**
 * Filter state <-> URL <-> API query.
 *
 * The URL is the single source of truth for filters, so a filtered view can be bookmarked or
 * shared ("aerial exports to the Netherlands in 2025"), and back/forward work. The SAME filter
 * object is sent to every endpoint, which keeps all views consistent (proposal Objective 3).
 *
 * Months are written YYYY-MM, matching the monthly Census data.
 */

export const ALL_MODES = ['maritime', 'aerial', 'other'];
export const DIRECTIONS = ['import', 'export'];
export const SCOPES = ['international', 'domestic'];

/** Default view: the most recent full year in the data, all modes, both directions. */
export const DEFAULT_FILTERS = Object.freeze({
  scope: '', // '' = all trade, 'international' = foreign countries, 'domestic' = U.S. mainland
  modes: ALL_MODES,
  start: '2025-01',
  end: '2025-12',
  direction: '',
  portId: '',
  partner: '', // country ISO code (CO) or U.S. mainland district (US-18)
});

const MONTH = /^\d{4}-(0[1-9]|1[0-2])$/;

/** URLSearchParams (or query string) -> clean filter object. Invalid values fall back to defaults. */
export function filtersFromSearch(search) {
  const p = typeof search === 'string' ? new URLSearchParams(search) : search;
  const f = { ...DEFAULT_FILTERS };

  if (p.has('modes')) {
    const modes = p.get('modes').split(',');
    f.modes = ALL_MODES.filter((m) => modes.includes(m)); // keep canonical order
  }
  if (p.has('start')) f.start = MONTH.test(p.get('start')) ? p.get('start') : '';
  if (p.has('end')) f.end = MONTH.test(p.get('end')) ? p.get('end') : '';
  if (DIRECTIONS.includes(p.get('direction'))) f.direction = p.get('direction');
  if (SCOPES.includes(p.get('scope'))) f.scope = p.get('scope');
  if (p.get('port')) f.portId = p.get('port');
  if (/^([A-Z]{2}|US-[A-Z0-9]+)$/.test(p.get('partner') ?? '')) f.partner = p.get('partner');
  return f;
}

/** Filters -> browser URL. Only non-default values are written, to keep links short. */
export function filtersToSearch(f) {
  const p = new URLSearchParams();
  if (f.scope) p.set('scope', f.scope);
  if (!sameModes(f.modes, DEFAULT_FILTERS.modes)) p.set('modes', f.modes.join(','));
  if (f.start !== DEFAULT_FILTERS.start) p.set('start', f.start);
  if (f.end !== DEFAULT_FILTERS.end) p.set('end', f.end);
  if (f.direction) p.set('direction', f.direction);
  if (f.portId) p.set('port', f.portId);
  if (f.partner) p.set('partner', f.partner);
  const s = p.toString();
  return s ? `?${s}` : '';
}

/** Filters -> the backend's query parameter names (see docs/API_CONTRACT.md). */
export function filtersToApiParams(f) {
  const q = {};
  if (f.scope) q.scope = f.scope;
  if (!sameModes(f.modes, ALL_MODES)) q.modes = f.modes.join(',');
  if (f.start) q.start = f.start;
  if (f.end) q.end = f.end;
  if (f.direction) q.direction = f.direction;
  if (f.portId) q.port_id = f.portId;
  if (f.partner) q.partner = f.partner;
  return q;
}

/** Checked in the browser before any request is made. Returns a message or null. */
export function validateFilters(f) {
  if (f.modes.length === 0) return 'Select at least one transport mode.';
  if (f.start && f.end && f.start > f.end) return 'The first month must be on or before the last month.';
  return null;
}

/** Filters that differ from the defaults (shown on the mobile "Filters" button). */
export function activeFilterCount(f) {
  let n = 0;
  if (f.scope) n += 1;
  if (!sameModes(f.modes, DEFAULT_FILTERS.modes)) n += 1;
  if (f.start !== DEFAULT_FILTERS.start || f.end !== DEFAULT_FILTERS.end) n += 1;
  if (f.direction) n += 1;
  if (f.portId) n += 1;
  if (f.partner) n += 1;
  return n;
}

export function sameModes(a, b) {
  return a.length === b.length && a.every((m) => b.includes(m));
}

/** Quick period choices, built from the months that actually exist in the data. */
export function periodPresets(months) {
  if (!months?.length) return [];
  const last = months[months.length - 1];
  const year = Number(last.slice(0, 4));
  const lastMonth = Number(last.slice(5, 7));
  const q = Math.floor((lastMonth - 1) / 3);
  const pad = (n) => String(n).padStart(2, '0');
  const has = (m) => months.includes(m);
  const presets = [
    { id: 'quarter', label: `Q${q + 1} ${year}`, start: `${year}-${pad(q * 3 + 1)}`, end: last },
    { id: 'year', label: `${year}`, start: `${year}-01`, end: `${year}-12` },
    { id: 'prev-year', label: `${year - 1}`, start: `${year - 1}-01`, end: `${year - 1}-12` },
    { id: 'all', label: 'All data', start: months[0], end: last },
  ];
  return presets.filter((p) => has(p.start) && has(p.end));
}
