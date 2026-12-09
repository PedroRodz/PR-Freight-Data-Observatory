/** Number, money and date formatting. Pure functions, easy to unit test. */

const nf0 = new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 });
const nf1 = new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 });
const compact = new Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 });

export const UNIT_LABELS = {
  t: 'tonnes',
  USD: 'US dollars',
  'USD/t': 'US dollars per tonne',
  '%': 'percent',
  count: '',
};

const missing = (v) => v === null || v === undefined || Number.isNaN(v);

/** "$34.2B", "$770.1M", "$8,443"; a decrease as "−$1.9B" (sign before the $, true minus sign). */
export function formatUSD(v) {
  if (missing(v)) return '—';
  if (v < 0) return `−${formatUSD(-v)}`;
  return v >= 100_000 ? `$${compact.format(v)}` : `$${nf0.format(v)}`;
}

/** Tonnes: "11.4M t", "28,788 t", "0.03 t"; a decrease as "−22.6K t". */
export function formatTonnes(v) {
  if (missing(v)) return '—';
  if (v < 0) return `−${formatTonnes(-v)}`;
  if (Math.abs(v) >= 100_000) return `${compact.format(v)} t`;
  if (Math.abs(v) < 1 && v !== 0) return `${v.toLocaleString('en-US', { maximumFractionDigits: 2 })} t`;
  return `${nf0.format(v)} t`;
}

export function formatInt(v) {
  return missing(v) ? '—' : nf0.format(v);
}

/** KPI-style value WITHOUT the unit (the KPI card shows the unit separately). */
export function formatValue(value, unit) {
  if (missing(value)) return '—';
  if (unit === '%') return `${nf1.format(value)}%`;
  if (unit === 'USD' || unit === 'USD/t') return formatUSD(value);
  if (Math.abs(value) >= 100_000) return compact.format(value);
  return Math.abs(value) < 100 && !Number.isInteger(value) ? nf1.format(value) : nf0.format(value);
}

/** Full, unabbreviated value with unit words, for screen readers and tooltips. */
export function formatFull(value, unit) {
  if (missing(value)) return 'no data';
  if (unit === '%') return `${nf1.format(value)} percent`;
  const words = UNIT_LABELS[unit] ?? unit ?? '';
  return `${nf1.format(value)}${words ? ` ${words}` : ''}`;
}

/** "+12.3%" / "−4%" (true minus sign) / null when there is nothing to compare. */
export function formatChange(pct) {
  if (missing(pct)) return null;
  if (pct === 0) return 'No change';
  return `${pct > 0 ? '+' : '−'}${nf1.format(Math.abs(pct))}%`;
}

/** Change of a value that is itself a percentage: "+0.2 pts". */
export function formatPoints(pts) {
  if (missing(pts)) return null;
  if (pts === 0) return 'No change';
  return `${pts > 0 ? '+' : '−'}${nf1.format(Math.abs(pts))} pts`;
}

/** Plain-language direction, so change is never conveyed by color or arrow alone. */
export function changeWords(delta, unitWords = 'percent') {
  if (missing(delta)) return 'no comparison available';
  if (delta === 0) return 'unchanged from the previous period';
  return `${delta > 0 ? 'up' : 'down'} ${nf1.format(Math.abs(delta))} ${unitWords} from the previous period`;
}

const monthFmt = new Intl.DateTimeFormat('en-US', { month: 'short', year: 'numeric', timeZone: 'UTC' });
const monthLongFmt = new Intl.DateTimeFormat('en-US', { month: 'long', year: 'numeric', timeZone: 'UTC' });

/** "2025-03" -> "Mar 2025" (long: "March 2025"); "2025-Q1" -> "Q1 2025"; "2025" -> "2025" */
export function formatPeriodLabel(key, { long = false } = {}) {
  if (/^\d{4}-\d{2}$/.test(key)) {
    const [y, m] = key.split('-').map(Number);
    return (long ? monthLongFmt : monthFmt).format(new Date(Date.UTC(y, m - 1, 1)));
  }
  if (/^\d{4}-Q\d$/.test(key)) return `${key.slice(5)} ${key.slice(0, 4)}`;
  return key ?? '';
}

/** "2025-01".."2025-12" -> "Jan 2025 – Dec 2025" (or one month) */
export function formatMonthRange(start, end) {
  if (!start) return '';
  return start === end ? formatPeriodLabel(start) : `${formatPeriodLabel(start)} – ${formatPeriodLabel(end)}`;
}

const dateTimeFmt = new Intl.DateTimeFormat('en-US', {
  year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: 'America/Puerto_Rico',
});

/** ISO-8601 UTC timestamp -> Puerto Rico local time for display. */
export function formatTimestamp(iso) {
  return iso ? dateTimeFmt.format(new Date(iso)) : '';
}

export function capitalize(s) {
  return s ? s[0].toUpperCase() + s.slice(1) : s;
}
