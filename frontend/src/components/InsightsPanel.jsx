import { api } from '../api/endpoints.js';
import { useApi } from '../hooks/useApi.js';
import { formatMonthRange } from '../lib/format.js';
import { AsyncBlock } from './AsyncBlock.jsx';

const CHANGED = new Set(['headline', 'mode_shift', 'partner_gainer', 'partner_decliner', 'port_gainer', 'port_decliner']);
const PATTERNS = new Set(['concentration', 'seasonality']);

/**
 * Smart agent output (proposal Objective 6). Every sentence is built by a fixed template on the
 * server from the numbers in its own evidence, so nothing here is free-form generated text.
 *
 * It fetches on its own: if the agent fails or is slow, the indicators, map and comparisons
 * are not affected (graceful degradation).
 */
export function InsightsPanel({ filters, filterKey, enabled }) {
  const res = useApi((signal) => api.insights(filters, { signal }), [filterKey], { enabled });

  return (
    <section className="panel" aria-labelledby="insights-h">
      <header className="panel__head">
        <h2 id="insights-h">Insights</h2>
        <span className="panel__note">Patterns found in the data for the current filters</span>
      </header>
      <div className="panel__body">
        <AsyncBlock result={res} label="insights" minHeight={140}>
          {(d) => {
            const changed = d.findings.filter((f) => CHANGED.has(f.kind));
            const patterns = d.findings.filter((f) => PATTERNS.has(f.kind));
            const groups = d.findings.find((f) => f.kind === 'partner_groups');
            return (
              <div className="insights">
                <p className="insights__period">
                  {formatMonthRange(d.period.current.start, d.period.current.end)}
                  {d.period.compared_with && (
                    <span className="kpis__vs">
                      {' '}
                      compared with the same months a year earlier ({formatMonthRange(d.period.compared_with.start, d.period.compared_with.end)})
                    </span>
                  )}
                </p>

                {d.findings.length === 0 && <p className="empty-note">There is nothing to report for these filters.</p>}

                {changed.length > 0 && (
                  <>
                    <h3 className="insights__sub">What changed</h3>
                    <ul className="insight-list">
                      {changed.map((f) => (
                        <li key={`${f.kind}-${f.evidence.id ?? ''}`}>{f.text}</li>
                      ))}
                    </ul>
                  </>
                )}

                {patterns.length > 0 && (
                  <>
                    <h3 className="insights__sub">Patterns</h3>
                    <ul className="insight-list">
                      {patterns.map((f) => (
                        <li key={f.kind}>{f.text}</li>
                      ))}
                    </ul>
                  </>
                )}

                <h3 className="insights__sub">Partner groups</h3>
                {groups ? (
                  <>
                    <p className="insights__lead">{groups.text}</p>
                    <ul className="insight-list">
                      {groups.evidence.groups.map((g) => (
                        <li key={g.label}>{g.text}</li>
                      ))}
                    </ul>
                  </>
                ) : (
                  <p className="field__hint">No groups shown: {d.groups_status}.</p>
                )}

                {d.notes.length > 0 && <p className="field__hint">{d.notes.join(' ')}</p>}
                <p className="field__hint">{d.disclaimer}</p>
              </div>
            );
          }}
        </AsyncBlock>
      </div>
    </section>
  );
}
