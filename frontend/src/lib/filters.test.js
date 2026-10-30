import { describe, expect, it } from 'vitest';
import {
  ALL_MODES,
  DEFAULT_FILTERS,
  activeFilterCount,
  filtersFromSearch,
  filtersToApiParams,
  filtersToSearch,
  periodPresets,
  validateFilters,
} from './filters.js';

describe('filters <-> URL', () => {
  it('defaults when the URL has no filters', () => {
    expect(filtersFromSearch('')).toEqual({ ...DEFAULT_FILTERS });
  });

  it('round-trips through the URL', () => {
    const f = { ...DEFAULT_FILTERS, scope: 'international', modes: ['aerial'], direction: 'export', portId: 'PR-SJU-AIR', partner: 'NL', start: '2024-01' };
    expect(filtersFromSearch(filtersToSearch(f))).toEqual(f);
  });

  it('writes nothing for the default view, so shared links stay short', () => {
    expect(filtersToSearch(DEFAULT_FILTERS)).toBe('');
  });

  it('ignores invalid values from a hand-edited URL', () => {
    const f = filtersFromSearch('?modes=boat,aerial&direction=sideways&start=2025-13&partner=colombia&scope=mars');
    expect(f.modes).toEqual(['aerial']);
    expect(f.direction).toBe('');
    expect(f.start).toBe('');
    expect(f.partner).toBe('');
    expect(f.scope).toBe('');
  });

  it('accepts U.S. district partners from the URL', () => {
    expect(filtersFromSearch('?scope=domestic&partner=US-18')).toMatchObject({ scope: 'domestic', partner: 'US-18' });
  });

  it('keeps modes in canonical order regardless of URL order', () => {
    expect(filtersFromSearch('?modes=other,maritime').modes).toEqual(['maritime', 'other']);
  });
});

describe('filters -> API params', () => {
  it('uses the backend parameter names', () => {
    const q = filtersToApiParams({ ...DEFAULT_FILTERS, scope: 'international', modes: ['maritime'], portId: 'PR-PON', partner: 'CO', direction: 'import' });
    expect(q).toEqual({ scope: 'international', modes: 'maritime', start: '2025-01', end: '2025-12', direction: 'import', port_id: 'PR-PON', partner: 'CO' });
  });

  it('omits modes when all are selected', () => {
    expect(filtersToApiParams({ ...DEFAULT_FILTERS, modes: ALL_MODES }).modes).toBeUndefined();
  });
});

describe('validation', () => {
  it('requires at least one mode', () => {
    expect(validateFilters({ ...DEFAULT_FILTERS, modes: [] })).toMatch(/at least one/);
  });
  it('rejects a first month after the last month', () => {
    expect(validateFilters({ ...DEFAULT_FILTERS, start: '2025-06', end: '2025-01' })).toMatch(/first month/);
  });
  it('accepts the defaults', () => {
    expect(validateFilters(DEFAULT_FILTERS)).toBeNull();
  });
});

describe('helpers', () => {
  it('counts active filters', () => {
    expect(activeFilterCount(DEFAULT_FILTERS)).toBe(0);
    expect(activeFilterCount({ ...DEFAULT_FILTERS, direction: 'import', modes: ['aerial'], scope: 'domestic' })).toBe(3);
  });

  it('builds period presets from the months in the data', () => {
    const months = ['2023', '2024', '2025'].flatMap((y) => Array.from({ length: 12 }, (_, i) => `${y}-${String(i + 1).padStart(2, '0')}`));
    const p = periodPresets(months);
    expect(p.find((x) => x.id === 'year')).toMatchObject({ start: '2025-01', end: '2025-12' });
    expect(p.find((x) => x.id === 'quarter')).toMatchObject({ label: 'Q4 2025', start: '2025-10', end: '2025-12' });
    expect(p.find((x) => x.id === 'all')).toMatchObject({ start: '2023-01', end: '2025-12' });
  });

  it('drops presets the data cannot fill', () => {
    const p = periodPresets(['2025-01', '2025-02', '2025-03']);
    expect(p.map((x) => x.id)).toEqual(['quarter', 'all']);
  });
});
