import { describe, expect, it } from 'vitest';
import { noComparisonReason, partialCoverageNotes } from './coverage.js';

const coverage = { international: { start: '2023-01', end: '2025-12' }, domestic: { start: '2025-01', end: '2025-12' } };

describe('coverage notes', () => {
  it('says which source does not cover the selected months', () => {
    expect(partialCoverageNotes(coverage, '', '2024-01', '2025-12')).toEqual(['U.S. mainland data covers only Jan 2025 – Dec 2025.']);
    expect(partialCoverageNotes(coverage, 'international', '2024-01', '2025-12')).toEqual([]);
    expect(partialCoverageNotes(coverage, '', '2025-01', '2025-12')).toEqual([]);
  });

  it('explains a missing comparison in plain language', () => {
    const period = { previous_has_data: false, previous_missing_scopes: ['domestic'] };
    expect(noComparisonReason(period, coverage)).toBe("U.S. mainland data starts in January 2025, so there's no earlier period to compare with.");
    expect(noComparisonReason({ previous_has_data: true }, coverage)).toBeNull();
  });
});
