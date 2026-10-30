/**
 * Plain-language notes about data coverage. The two sources don't cover the same months
 * (foreign trade 2023–2025, U.S. mainland trade from 2025), and the UI must say so instead of
 * letting a missing source look like a drop or a jump.
 */
import { formatMonthRange, formatPeriodLabel } from './format.js';
import { SCOPE_LABELS } from './modes.js';

const scopesIn = (coverage, scope) => (scope ? [scope] : Object.keys(coverage ?? {})).filter((sc) => coverage?.[sc]);

/** Sources that only cover part of start..end, e.g. "U.S. mainland data covers only Jan 2025 – Dec 2025." */
export function partialCoverageNotes(coverage, scope, start, end) {
  return scopesIn(coverage, scope)
    .filter((sc) => coverage[sc].start > start || coverage[sc].end < end)
    .map((sc) => `${SCOPE_LABELS[sc]} data covers only ${formatMonthRange(coverage[sc].start, coverage[sc].end)}.`);
}

/** Why there is no previous-period comparison, or null if there is one. */
export function noComparisonReason(period, coverage) {
  if (!period || period.previous_has_data) return null;
  const missing = period.previous_missing_scopes ?? [];
  if (missing.length && coverage) {
    const names = missing.map((sc) => `${SCOPE_LABELS[sc]} data starts in ${formatPeriodLabel(coverage[sc].start, { long: true })}`);
    return `${names.join('; ')}, so there's no earlier period to compare with.`;
  }
  return 'There is no earlier data to compare with.';
}
