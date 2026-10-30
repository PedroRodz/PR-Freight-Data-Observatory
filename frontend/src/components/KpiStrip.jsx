import { api } from '../api/endpoints.js';
import { useApi } from '../hooks/useApi.js';
import { changeWords, formatChange, formatFull, formatMonthRange, formatPoints, formatValue } from '../lib/format.js';
import { noComparisonReason, partialCoverageNotes } from '../lib/coverage.js';
import { AsyncBlock } from './AsyncBlock.jsx';

const UNIT_SUFFIX = { t: 't', USD: '', 'USD/t': '/t', '%': '', count: '' };

/**
 * Key freight indicators (proposal Objective 4: at least 5, recomputed for every filter).
 * Change versus the previous period is shown with sign + arrow + words, never color alone,
 * and in neutral ink: more trade isn't automatically "good", so green/red would mislead.
 */
export function KpiStrip({ filters, filterKey, enabled }) {
  const res = useApi((signal) => api.kpis(filters, { signal }), [filterKey], { enabled, track: 'kpis', trackKey: filterKey });

  return (
    <section className="kpis" aria-labelledby="kpi-heading">
      <h2 id="kpi-heading" className="sr-only">
        Key freight indicators
      </h2>
      <AsyncBlock result={res} label="key indicators" minHeight={104}>
        {(d) => {
          const notes = [
            noComparisonReason(d.period, d.coverage),
            ...partialCoverageNotes(d.coverage, filters.scope, d.period.current.start, d.period.current.end),
          ].filter(Boolean);
          return (
          <>
            <p className="kpis__period">
              {formatMonthRange(d.period.current.start, d.period.current.end)}
              {d.period.previous_has_data && (
                <span className="kpis__vs"> compared with {formatMonthRange(d.period.previous.start, d.period.previous.end)}</span>
              )}
            </p>
            {notes.length > 0 && <p className="kpis__note">{notes.join(' ')}</p>}
            <dl className="kpis__grid">
              {d.kpis.map((k) => (
                <KpiCell key={k.key} kpi={k} />
              ))}
            </dl>
          </>
          );
        }}
      </AsyncBlock>
    </section>
  );
}

export function KpiCell({ kpi }) {
  // A KPI that is itself a percentage changes in percentage POINTS (92.5% -> 92.7% is +0.2 pts).
  const isPct = kpi.unit === '%';
  const hasPrev = kpi.previous !== null && kpi.previous !== undefined && kpi.value !== null;
  const delta = isPct ? (hasPrev ? Math.round((kpi.value - kpi.previous) * 10) / 10 : null) : kpi.change_pct;
  const change = isPct ? formatPoints(delta) : formatChange(delta);
  const arrow = delta > 0 ? '▲' : delta < 0 ? '▼' : '';
  return (
    <div className="kpi" title={kpi.description}>
      <dt className="kpi__label">{kpi.label}</dt>
      <dd className="kpi__value">
        <span aria-hidden="true">
          <span className="kpi__num">{formatValue(kpi.value, kpi.unit)}</span>
          {UNIT_SUFFIX[kpi.unit] && <span className="kpi__unit"> {UNIT_SUFFIX[kpi.unit]}</span>}
        </span>
        <span className="sr-only">{formatFull(kpi.value, kpi.unit)}</span>
      </dd>
      <dd className="kpi__change">
        {change ? (
          <>
            <span aria-hidden="true">
              {arrow} {change}
            </span>
            <span className="sr-only">{changeWords(delta, isPct ? 'percentage points' : 'percent')}</span>
          </>
        ) : (
          <span className="kpi__change--none">{kpi.value === null ? 'Not available' : 'No comparison'}</span>
        )}
      </dd>
    </div>
  );
}
