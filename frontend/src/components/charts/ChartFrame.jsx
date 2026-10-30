import { useId, useState } from 'react';

/**
 * Wraps every chart with:
 *  - a text description (aria-describedby) so screen-reader users get the takeaway,
 *  - a "Show as table" toggle, so no information is available only as a picture (WCAG 1.1.1),
 *  - an optional row of controls (metric switches) above the plot.
 */
export function ChartFrame({ title, description, controls, legend, table, children }) {
  const [asTable, setAsTable] = useState(false);
  const descId = useId();
  return (
    <figure className="chart-frame">
      <div className="chart-frame__top">
        <figcaption>
          <span className="chart-frame__title">{title}</span>
          <span id={descId} className="chart-frame__desc">
            {description}
          </span>
        </figcaption>
        <div className="chart-frame__controls">
          {controls}
          <button type="button" className="btn btn--quiet btn--small" aria-pressed={asTable} onClick={() => setAsTable((v) => !v)}>
            {asTable ? 'Show chart' : 'Show as table'}
          </button>
        </div>
      </div>
      {!asTable && legend}
      <div aria-describedby={descId}>{asTable ? table : children}</div>
    </figure>
  );
}

/** Small segmented control used for metric switches. Built on radio inputs, so it is keyboard accessible for free. */
export function Segmented({ label, value, options, onChange }) {
  const name = useId();
  return (
    <fieldset className="segmented">
      <legend className="sr-only">{label}</legend>
      {options.map((o) => (
        <label key={o.value} className={o.value === value ? 'segmented__opt is-on' : 'segmented__opt'}>
          <input type="radio" name={name} value={o.value} checked={o.value === value} onChange={() => onChange(o.value)} />
          {o.label}
        </label>
      ))}
    </fieldset>
  );
}

export function ModeLegend({ modes, extra }) {
  return (
    <ul className="legend" aria-label="Legend">
      {modes.map((m) => (
        <li key={m}>
          <span className="swatch" style={{ background: `var(--mode-${m})` }} aria-hidden="true" />
          {m[0].toUpperCase() + m.slice(1)}
        </li>
      ))}
      {extra}
    </ul>
  );
}

/** Generic accessible data table used by every "Show as table" toggle. */
export function DataTable({ caption, columns, rows, rowKey }) {
  return (
    <div className="table-scroll" tabIndex={0} role="region" aria-label={caption}>
      <table className="data-table">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c.key} scope="col" className={c.numeric ? 'num' : undefined}>
                {c.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={rowKey ? rowKey(r) : i}>
              {columns.map((c, j) =>
                j === 0 ? (
                  <th key={c.key} scope="row">
                    {c.render ? c.render(r) : r[c.key]}
                  </th>
                ) : (
                  <td key={c.key} className={c.numeric ? 'num' : undefined}>
                    {c.render ? c.render(r) : r[c.key]}
                  </td>
                ),
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
