import { useEffect, useState } from 'react';
import { api } from '../api/endpoints.js';
import { useApi } from '../hooks/useApi.js';
import { formatInt, formatPeriodLabel } from '../lib/format.js';
import { MODE_META } from '../lib/modes.js';
import { AsyncBlock } from './AsyncBlock.jsx';

const PAGE = 25;
const SORTABLE = [
  { key: 'period', label: 'Month' },
  { key: 'weight_t', label: 'Weight (t)' },
  { key: 'value_usd', label: 'Value (USD)' },
];

/**
 * Paginated, sortable list of the monthly flow records behind every chart. It doubles as the
 * accessible alternative to the map: everything the map draws can be read here row by row.
 */
export function FlowsTable({ filters, filterKey, enabled }) {
  const [sort, setSort] = useState('-value_usd');
  const [offset, setOffset] = useState(0);

  useEffect(() => setOffset(0), [filterKey, sort]);

  const res = useApi((signal) => api.flows(filters, { limit: PAGE, offset, sort }, { signal }), [filterKey, offset, sort], { enabled });

  const toggleSort = (key) => setSort((s) => (s === `-${key}` ? key : `-${key}`));
  const ariaSort = (key) => (sort === key ? 'ascending' : sort === `-${key}` ? 'descending' : 'none');

  return (
    <section className="panel" aria-labelledby="flows-h">
      <div className="panel__head">
        <h2 id="flows-h">Trade records</h2>
        {res.data && (
          <span className="panel__note" aria-live="polite">
            {res.data.total === 0
              ? 'No matching records'
              : `${formatInt(offset + 1)}–${formatInt(Math.min(offset + PAGE, res.data.total))} of ${formatInt(res.data.total)}`}
          </span>
        )}
      </div>
      <div className="panel__body">
        <p className="field__hint table-intro">
          Each row is one month of trade between Puerto Rico and one partner, in one direction, by one transport mode. Foreign trade is by
          port; U.S. mainland trade is for the island as a whole.
        </p>
        <AsyncBlock result={res} label="trade records" isEmpty={(d) => d.total === 0} empty="No records match these filters. Widen the period or select more modes.">
          {(d) => (
            <>
              <div className="table-scroll" tabIndex={0} role="region" aria-label="Trade records table, scrolls horizontally">
                <table className="data-table">
                  <caption className="sr-only">Monthly trade records matching the current filters</caption>
                  <thead>
                    <tr>
                      <th scope="col" aria-sort={ariaSort('period')}>
                        <SortButton col={SORTABLE[0]} sort={sort} onClick={toggleSort} />
                      </th>
                      <th scope="col">Direction</th>
                      <th scope="col">Mode</th>
                      <th scope="col">Port</th>
                      <th scope="col">Partner</th>
                      <th scope="col" className="num" aria-sort={ariaSort('weight_t')}>
                        <SortButton col={SORTABLE[1]} sort={sort} onClick={toggleSort} />
                      </th>
                      <th scope="col" className="num" aria-sort={ariaSort('value_usd')}>
                        <SortButton col={SORTABLE[2]} sort={sort} onClick={toggleSort} />
                      </th>
                      <th scope="col" className="num">
                        Containerized
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.items.map((f) => (
                      <tr key={f.flow_id}>
                        <th scope="row" className="nowrap">
                          {formatPeriodLabel(f.period)}
                        </th>
                        <td>{f.direction === 'import' ? 'Import' : 'Export'}</td>
                        <td className="nowrap">
                          <span className="swatch" style={{ background: `var(--mode-${f.mode})` }} aria-hidden="true" />
                          {MODE_META[f.mode]?.label}
                        </td>
                        <td>{f.port_name}</td>
                        <td>
                          {f.partner_name}
                          {f.scope === 'domestic' && <span className="muted"> (U.S.)</span>}
                        </td>
                        <td className="num">{f.weight_t === null ? <span className="muted">{f.mode === 'other' ? 'n/a' : 'not recorded'}</span> : f.weight_t.toLocaleString('en-US', { maximumFractionDigits: 1 })}</td>
                        <td className="num">{formatInt(f.value_usd)}</td>
                        <td className="num">
                          {f.mode === 'maritime' && f.weight_t && f.containerized_weight_t !== null ? `${Math.round((100 * f.containerized_weight_t) / f.weight_t)}%` : ''}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="pager">
                <button type="button" className="btn btn--secondary btn--small" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>
                  Previous page
                </button>
                <button type="button" className="btn btn--secondary btn--small" disabled={offset + PAGE >= d.total} onClick={() => setOffset(offset + PAGE)}>
                  Next page
                </button>
                <span className="pager__note">Containerized = share of the vessel weight that moved in containers (foreign trade only).</span>
              </div>
            </>
          )}
        </AsyncBlock>
      </div>
    </section>
  );
}

function SortButton({ col, sort, onClick }) {
  const dir = sort === col.key ? '↑' : sort === `-${col.key}` ? '↓' : '↕';
  return (
    <button type="button" className="sort-btn" onClick={() => onClick(col.key)}>
      {col.label}
      <span aria-hidden="true" className="sort-btn__dir">
        {dir}
      </span>
    </button>
  );
}
