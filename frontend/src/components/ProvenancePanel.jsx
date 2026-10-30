import { api } from '../api/endpoints.js';
import { useApi } from '../hooks/useApi.js';
import { formatInt, formatMonthRange, formatTimestamp, formatUSD } from '../lib/format.js';
import { AsyncBlock } from './AsyncBlock.jsx';
import { DataTable } from './charts/ChartFrame.jsx';

/**
 * Where the numbers come from and what happened to the raw data on the way in: the ingestion
 * pipeline's report (proposal feedback 4a / 5a: error reporting and data provenance).
 */
export function ProvenancePanel() {
  const res = useApi((signal) => api.ingestionReport({ signal }), []);
  return (
    <section className="panel" aria-labelledby="prov-h">
      <details className="provenance">
        <summary>
          <h2 id="prov-h">Data sources and quality</h2>
          {res.data && (
            <span className="panel__note">
              {formatInt(res.data.flows)} trade records from {res.data.sources.length + (res.data.domestic?.files ?? 0)} Census files
            </span>
          )}
        </summary>
        <div className="panel__body">
          <AsyncBlock result={res} label="the data quality report">
            {(r) => {
              const t = r.totals;
              const steps = [
                ['Columns read from the files', t.columns_read],
                ['Empty (no trade recorded), skipped', t.empty_skipped],
                ['Annual totals, used only as a check', t.annual_totals_set_aside],
                ['Duplicate records removed', t.duplicates_removed],
                ['Conflicting duplicates (reported)', t.conflicting_duplicates],
                ['Unknown port or country (rejected)', t.unknown_port + t.unknown_country],
                ['Monthly records used', t.monthly_records_used],
              ];
              return (
                <div className="prov-grid">
                  <div>
                    <h3>Foreign trade files</h3>
                    <DataTable
                      caption="Source files"
                      rowKey={(s) => s.file}
                      rows={r.sources}
                      columns={[
                        { key: 'file', label: 'File' },
                        { key: 'direction', label: 'Contains', render: (s) => (s.direction === 'import' ? 'Imports' : 'Exports') },
                        { key: 'accessed_on', label: 'Downloaded' },
                        { key: 'monthly_records_used', label: 'Records used', numeric: true, render: (s) => formatInt(s.monthly_records_used) },
                      ]}
                    />
                    <p className="field__hint">
                      Foreign trade: U.S. Census Bureau, USA Trade Online, port-level data, all commodities. U.S. mainland trade: U.S. Census Bureau,
                      Trade with U.S. Possessions (POSHS10M), summed over all commodities. Processed {formatTimestamp(r.run_at)}. Weights converted from
                      kilograms to tonnes.
                    </p>
                    <h3 className="prov-sub">How the data was handled</h3>
                    <ul className="policy-list">
                      {r.policies.map((p) => (
                        <li key={p}>{p}</li>
                      ))}
                    </ul>
                  </div>
                  <div>
                    <h3>Foreign trade: from raw columns to records</h3>
                    <ul className="reason-list">
                      {steps.map(([label, n]) => (
                        <li key={label}>
                          <span>{label}</span>
                          <span className="num">{formatInt(n)}</span>
                        </li>
                      ))}
                    </ul>
                    {r.domestic && (
                      <>
                        <h3>U.S. mainland files</h3>
                        <ul className="reason-list">
                          <li>
                            <span>Monthly files read ({formatMonthRange(r.coverage.domestic.start, r.coverage.domestic.end)})</span>
                            <span className="num">{formatInt(r.domestic.files)}</span>
                          </li>
                          <li>
                            <span>Commodity lines read</span>
                            <span className="num">{formatInt(r.domestic.lines_read)}</span>
                          </li>
                          <li>
                            <span>Other U.S. territories, skipped</span>
                            <span className="num">{formatInt(r.domestic.other_possessions_skipped)}</span>
                          </li>
                          <li>
                            <span>No trade that month (year-to-date only), skipped</span>
                            <span className="num">{formatInt(r.domestic.zero_month_skipped)}</span>
                          </li>
                          <li>
                            <span>Lines used</span>
                            <span className="num">{formatInt(r.domestic.lines_used)}</span>
                          </li>
                          <li>
                            <span>Year-to-date totals that don't match their months</span>
                            <span className="num">{formatInt(r.domestic.ytd_check_mismatches)}</span>
                          </li>
                          <li>
                            <span>Low-value and mail shipments (no mainland location)</span>
                            <span className="num">{formatUSD(r.domestic.unmapped_value_usd)}</span>
                          </li>
                        </ul>
                      </>
                    )}
                    <h3>Checks and gaps</h3>
                    <ul className="reason-list">
                      <li>
                        <span>Annual totals that don't match their months</span>
                        <span className="num">{formatInt(t.annual_check_mismatches)}</span>
                      </li>
                      <li>
                        <span>Records with value but no weight</span>
                        <span className="num">{formatInt(t.flows_missing_weight + (r.domestic?.flows_missing_weight ?? 0))}</span>
                      </li>
                      <li>
                        <span>Value moved by other methods (no weight)</span>
                        <span className="num">{formatUSD(t.other_value_usd + (r.domestic?.other_value_usd ?? 0))}</span>
                      </li>
                      <li>
                        <span>Countries placed on the map by hand</span>
                        <span className="num">{formatInt(r.reference.countries_by_match.manual)}</span>
                      </li>
                    </ul>
                  </div>
                </div>
              );
            }}
          </AsyncBlock>
        </div>
      </details>
    </section>
  );
}
