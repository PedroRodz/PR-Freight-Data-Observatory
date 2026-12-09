import { describe, expect, it } from 'vitest';
import {
  changeWords,
  formatChange,
  formatFull,
  formatMonthRange,
  formatPeriodLabel,
  formatPoints,
  formatTimestamp,
  formatTonnes,
  formatUSD,
  formatValue,
} from './format.js';

describe('money and weight', () => {
  it('shortens large dollar amounts', () => {
    expect(formatUSD(34215578047)).toBe('$34.2B');
    expect(formatUSD(770129157)).toBe('$770.1M');
    expect(formatUSD(8443)).toBe('$8,443');
  });
  it('formats tonnes, including tiny air shipments', () => {
    expect(formatTonnes(11380264.3)).toBe('11.4M t');
    expect(formatTonnes(28787)).toBe('28,787 t');
    expect(formatTonnes(0.034)).toBe('0.03 t');
  });
  it('puts the minus sign before the $ for decreases (regression: the table showed "$-2B")', () => {
    expect(formatUSD(-1_950_000_000)).toBe('−$2B');
    expect(formatUSD(-8443)).toBe('−$8,443');
    expect(formatTonnes(-22_600)).toBe('−22,600 t');
    expect(formatTonnes(-1_200_000)).toBe('−1.2M t');
  });
  it('shows a dash for missing values instead of 0 or NaN', () => {
    expect(formatUSD(null)).toBe('—');
    expect(formatTonnes(undefined)).toBe('—');
    expect(formatValue(null, 't')).toBe('—');
  });
});

describe('KPI values', () => {
  it('formats by unit', () => {
    expect(formatValue(11380264.3, 't')).toBe('11.4M');
    expect(formatValue(34215578047, 'USD')).toBe('$34.2B');
    expect(formatValue(2982.54, 'USD/t')).toBe('$2,983');
    expect(formatValue(149, 'count')).toBe('149');
    expect(formatValue(93, '%')).toBe('93%');
  });
  it('spells out units for screen readers', () => {
    expect(formatFull(580327, 't')).toBe('580,327 tonnes');
    expect(formatFull(2982.5, 'USD/t')).toBe('2,982.5 US dollars per tonne');
  });
});

describe('change formatting', () => {
  it('uses a true minus sign and explicit plus', () => {
    expect(formatChange(16.33)).toBe('+16.3%');
    expect(formatChange(-4)).toBe('−4%');
  });
  it('says "No change" for zero and null for no comparison', () => {
    expect(formatChange(0)).toBe('No change');
    expect(formatChange(null)).toBeNull();
  });
  it('formats percentage points for percentage KPIs', () => {
    expect(formatPoints(0.5)).toBe('+0.5 pts');
  });
  it('describes change in words for screen readers', () => {
    expect(changeWords(-4)).toBe('down 4 percent from the previous period');
    expect(changeWords(null)).toBe('no comparison available');
  });
});

describe('periods and dates', () => {
  it('labels months, quarters and years', () => {
    expect(formatPeriodLabel('2025-03')).toBe('Mar 2025');
    expect(formatPeriodLabel('2025-03', { long: true })).toBe('March 2025');
    expect(formatPeriodLabel('2025-Q1')).toBe('Q1 2025');
    expect(formatPeriodLabel('2025')).toBe('2025');
  });
  it('labels month ranges', () => {
    expect(formatMonthRange('2025-01', '2025-12')).toBe('Jan 2025 – Dec 2025');
    expect(formatMonthRange('2025-03', '2025-03')).toBe('Mar 2025');
  });
  it('shows UTC timestamps in Puerto Rico time (UTC-4)', () => {
    expect(formatTimestamp('2025-03-05T18:00:00Z')).toContain('02:00 PM');
  });
});
