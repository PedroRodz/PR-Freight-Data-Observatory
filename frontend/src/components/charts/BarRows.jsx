import { useRef, useState } from 'react';
import { Tooltip } from './Tooltip.jsx';

/**
 * Horizontal bar rows, single or stacked. Built with HTML rather than SVG so labels wrap and
 * reflow on small screens. Marks follow the dataviz spec: thin bars, 4px rounded data-end,
 * 2px surface gap between stacked segments, values in text ink (never the series color).
 *
 * rows: [{ key, label, sublabel?, valueText, segments: [{ key, value, color, name }], tooltip? }]
 */
export function BarRows({ rows, max, ariaLabel }) {
  const ref = useRef(null);
  const [hover, setHover] = useState(null);
  const top = max ?? Math.max(1, ...rows.map((r) => r.segments.reduce((a, s) => a + Math.max(0, s.value), 0)));

  const onMove = (e, row) => {
    const box = ref.current.getBoundingClientRect();
    setHover({ row, x: e.clientX - box.left, y: e.clientY - box.top, w: box.width });
  };

  return (
    <div className="bar-rows" ref={ref} role="img" aria-label={ariaLabel} onMouseLeave={() => setHover(null)}>
      {rows.map((row) => (
        <div key={row.key} className="bar-row" onMouseMove={(e) => onMove(e, row)}>
          <div className="bar-row__label">
            <span>{row.label}</span>
            {row.sublabel && <span className="bar-row__sub">{row.sublabel}</span>}
          </div>
          <div className="bar-row__track">
            {row.segments.map((s) =>
              s.value > 0 ? (
                <span
                  key={s.key}
                  className="bar-row__seg"
                  style={{ width: `${(100 * s.value) / top}%`, background: s.color }}
                />
              ) : null,
            )}
          </div>
          <div className="bar-row__value">{row.valueText}</div>
        </div>
      ))}
      {hover && (
        <Tooltip x={hover.x} y={hover.y} containerWidth={hover.w}>
          <strong>{hover.row.label}</strong>
          {hover.row.tooltip ?? (
            <dl>
              {hover.row.segments.map((s) => (
                <div key={s.key} className="tooltip__row">
                  <dt>
                    <span className="swatch" style={{ background: s.color }} aria-hidden="true" />
                    {s.name}
                  </dt>
                  <dd>{s.display ?? s.value}</dd>
                </div>
              ))}
            </dl>
          )}
        </Tooltip>
      )}
    </div>
  );
}
