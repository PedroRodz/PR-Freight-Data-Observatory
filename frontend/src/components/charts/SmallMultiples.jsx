import { useState } from 'react';
import { formatPeriodLabel } from '../../lib/format.js';
import { MODE_META } from '../../lib/modes.js';
import { useElementWidth } from '../../hooks/useElementWidth.js';
import { Tooltip } from './Tooltip.jsx';

const H = 150;
const tickFormat = new Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 });
const PAD = { top: 12, right: 12, bottom: 24, left: 52 };

/**
 * One small line chart per transport mode, each with its OWN y-axis.
 *
 * Why not one chart with three lines? Sea freight is hundreds of times heavier than air freight, so on a
 * shared axis the aerial line would be flat at zero, and a dual-axis chart would
 * be misleading. Small multiples keep each mode's trend readable and honest.
 */
export function SmallMultiples({ series, modes, formatY, formatTick, metricLabel }) {
  return (
    <div className="small-multiples">
      {modes.map((m) => (
        <ModeLine key={m} mode={m} series={series} formatY={formatY} formatTick={formatTick ?? ((v) => tickFormat.format(v))} metricLabel={metricLabel} />
      ))}
    </div>
  );
}

export function niceMax(v) {
  if (v <= 0) return 1;
  const p = 10 ** Math.floor(Math.log10(v));
  const n = v / p;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * p;
}

function ModeLine({ mode, series, formatY, formatTick, metricLabel }) {
  const [wrapRef, W] = useElementWidth();
  const [hover, setHover] = useState(null);
  const values = series.map((p) => p[mode] ?? 0);
  const yMax = niceMax(Math.max(...values, 0));
  const n = series.length;
  const x = (i) => PAD.left + (n <= 1 ? 0 : (i * (W - PAD.left - PAD.right)) / (n - 1));
  const y = (v) => PAD.top + (H - PAD.top - PAD.bottom) * (1 - v / yMax);
  const path = values.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join('');
  const ticks = [0, yMax / 2, yMax];
  const label = MODE_META[mode]?.label ?? mode;

  // x-axis labels: first, last, and the first period of each year in between (if there's room)
  const xLabels = series
    .map((p, i) => ({ i, p: p.period }))
    .filter(({ i, p }) => i === 0 || i === n - 1 || (/-01$|-Q1$/.test(p) && x(i) - PAD.left > 70 && W - PAD.right - x(i) > 70));

  const onMove = (e) => {
    const box = e.currentTarget.getBoundingClientRect();
    const sx = e.clientX - box.left;
    const i = Math.max(0, Math.min(n - 1, Math.round(((sx - PAD.left) / (W - PAD.left - PAD.right)) * (n - 1))));
    setHover(i);
  };

  const summary = n
    ? `${label} ${metricLabel.toLowerCase()} from ${formatPeriodLabel(series[0].period)} to ${formatPeriodLabel(series[n - 1].period)}: ` +
      `starts at ${formatY(values[0])}, ends at ${formatY(values[n - 1])}, peak ${formatY(Math.max(...values))}.`
    : `No ${label.toLowerCase()} data.`;

  return (
    <div className="mini-chart">
      <div className="mini-chart__head">
        <span className="swatch swatch--line" style={{ background: `var(--mode-${mode})` }} aria-hidden="true" />
        <span className="mini-chart__title">{label}</span>
      </div>
      <div className="mini-chart__plot" ref={wrapRef} onMouseLeave={() => setHover(null)}>
        <svg width={W} height={H} role="img" aria-label={summary} onMouseMove={onMove}>
          {ticks.map((t) => (
            <g key={t}>
              <line className="grid" x1={PAD.left} x2={W - PAD.right} y1={y(t)} y2={y(t)} />
              <text className="axis-label" x={PAD.left - 8} y={y(t) + 4} textAnchor="end">
                {formatTick(t)}
              </text>
            </g>
          ))}
          {xLabels.map(({ i, p }) => (
            <text key={p} className="axis-label" x={x(i)} y={H - 6} textAnchor={i === 0 ? 'start' : i === n - 1 ? 'end' : 'middle'}>
              {formatPeriodLabel(p)}
            </text>
          ))}
          <path d={path} fill="none" stroke={`var(--mode-${mode})`} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
          {hover !== null && (
            <>
              <line className="crosshair" x1={x(hover)} x2={x(hover)} y1={PAD.top} y2={H - PAD.bottom} />
              <circle cx={x(hover)} cy={y(values[hover])} r="4.5" fill={`var(--mode-${mode})`} className="hover-dot" />
            </>
          )}
        </svg>
        {hover !== null && (
          <Tooltip x={x(hover)} y={y(values[hover])} containerWidth={W}>
            <strong>{formatPeriodLabel(series[hover].period)}</strong>
            <div>
              {label}: {formatY(values[hover])}
            </div>
          </Tooltip>
        )}
      </div>
    </div>
  );
}
