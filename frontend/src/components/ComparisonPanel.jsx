import { useId, useRef, useState } from 'react';
import { api } from '../api/endpoints.js';
import { useApi } from '../hooks/useApi.js';
import { capitalize, formatChange, formatInt, formatMonthRange, formatTonnes, formatUSD } from '../lib/format.js';
import { noComparisonReason, partialCoverageNotes } from '../lib/coverage.js';
import { MODE_META, PARTNER_TYPE_LABELS, PORT_KIND_LABELS, SCOPE_LABELS } from '../lib/modes.js';
import { AsyncBlock } from './AsyncBlock.jsx';
import { BarRows } from './charts/BarRows.jsx';
import { ChartFrame, DataTable, ModeLegend, Segmented } from './charts/ChartFrame.jsx';
import { SmallMultiples } from './charts/SmallMultiples.jsx';

const TABS = [
  { id: 'mode', label: 'By mode' },
  { id: 'scope', label: 'Foreign vs mainland' },
  { id: 'period', label: 'Versus previous period' },
  { id: 'ports', label: 'Ports' },
  { id: 'partners', label: 'Partners' },
  { id: 'time', label: 'Over time' },
];

const WEIGHT_OR_VALUE = [
  { value: 'weight_t', label: 'Weight' },
  { value: 'value_usd', label: 'Value' },
];
const fmtFor = (metric) => (metric === 'weight_t' ? formatTonnes : formatUSD);
const tickCompact = new Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 });
const modeLabel = (m) => MODE_META[m]?.label ?? capitalize(m);

/**
 * Comparative analytics (proposal Objective 5: at least 3 comparison types; there are 5).
 * Only the active tab fetches, and it is registered with the refresh timer.
 */
export function ComparisonPanel({ filters, filterKey, enabled }) {
  const [tab, setTab] = useState('mode');
  const tabRefs = useRef({});
  const baseId = useId();

  // Arrow keys move between tabs (WAI-ARIA tabs pattern)
  const onKeyDown = (e) => {
    const i = TABS.findIndex((t) => t.id === tab);
    const next = { ArrowRight: TABS[(i + 1) % TABS.length], ArrowLeft: TABS[(i - 1 + TABS.length) % TABS.length], Home: TABS[0], End: TABS[TABS.length - 1] }[e.key];
    if (next) {
      e.preventDefault();
      setTab(next.id);
      tabRefs.current[next.id]?.focus();
    }
  };

  const props = { filters, filterKey, enabled };
  return (
    <section className="panel" aria-labelledby={`${baseId}-h`}>
      <div className="panel__head">
        <h2 id={`${baseId}-h`}>Compare</h2>
        <div role="tablist" aria-label="Comparison type" className="tabs" onKeyDown={onKeyDown}>
          {TABS.map((t) => (
            <button
              key={t.id}
              ref={(el) => (tabRefs.current[t.id] = el)}
              role="tab"
              id={`${baseId}-tab-${t.id}`}
              aria-selected={tab === t.id}
              aria-controls={`${baseId}-panel`}
              tabIndex={tab === t.id ? 0 : -1}
              className="tab"
              onClick={() => setTab(t.id)}
            >
              {t.label}
            </button>
          ))}
        </div>
      </div>
      <div role="tabpanel" id={`${baseId}-panel`} aria-labelledby={`${baseId}-tab-${tab}`} className="panel__body">
        {tab === 'mode' && <ByMode {...props} />}
        {tab === 'scope' && <ByScope {...props} />}
        {tab === 'period' && <PeriodOverPeriod {...props} />}
        {tab === 'ports' && <Ranked {...props} kind="ports" />}
        {tab === 'partners' && <Ranked {...props} kind="partners" />}
        {tab === 'time' && <OverTime {...props} />}
      </div>
    </section>
  );
}

// ── By mode ──────────────────────────────────────────────────────────
const MODE_METRICS = [
  { value: 'weight_t', label: 'Weight', fmt: formatTonnes },
  { value: 'value_usd', label: 'Value', fmt: formatUSD },
  { value: 'value_per_t', label: 'Value per tonne', fmt: (v) => (v === null ? '—' : `${formatUSD(v)}/t`) },
];

function ByMode({ filters, filterKey, enabled }) {
  const [metric, setMetric] = useState('value_usd');
  const m = MODE_METRICS.find((x) => x.value === metric);
  const res = useApi((signal) => api.byMode(filters, { signal }), [filterKey], { enabled, track: 'comparison', trackKey: filterKey });
  return (
    <AsyncBlock result={res} label="the mode comparison" isEmpty={(d) => d.rows.every((r) => r.flows === 0)} empty="No trade matches these filters.">
      {(d) => {
        const rows = d.rows.filter((r) => filters.modes.includes(r.mode));
        const air = rows.find((r) => r.mode === 'aerial');
        const sea = rows.find((r) => r.mode === 'maritime');
        const desc =
          air && sea && air.flows && sea.flows
            ? `Air carries ${air.weight_share_pct}% of the weight but ${air.value_share_pct}% of the value; sea carries ${sea.weight_share_pct}% of the weight.`
            : 'Weight and value by transport mode.';
        return (
          <ChartFrame
            title={`${m.label} by transport mode`}
            description={desc}
            controls={<Segmented label="Metric" value={metric} options={MODE_METRICS} onChange={setMetric} />}
            table={
              <DataTable
                caption="Comparison by transport mode"
                rowKey={(r) => r.mode}
                rows={rows}
                columns={[
                  { key: 'mode', label: 'Mode', render: (r) => modeLabel(r.mode) },
                  { key: 'weight_t', label: 'Weight (t)', numeric: true, render: (r) => (r.weight_t === null ? 'No data' : formatInt(r.weight_t)) },
                  { key: 'weight_share_pct', label: 'Share of weight', numeric: true, render: (r) => (r.weight_share_pct === null ? '—' : `${r.weight_share_pct}%`) },
                  { key: 'value_usd', label: 'Value (USD)', numeric: true, render: (r) => formatInt(r.value_usd) },
                  { key: 'value_share_pct', label: 'Share of value', numeric: true, render: (r) => `${r.value_share_pct}%` },
                  { key: 'value_per_t', label: 'USD per tonne', numeric: true, render: (r) => formatInt(r.value_per_t) },
                  { key: 'flows', label: 'Records', numeric: true, render: (r) => formatInt(r.flows) },
                ]}
              />
            }
          >
            <BarRows
              ariaLabel={`${m.label} by transport mode`}
              rows={rows.map((r) => ({
                key: r.mode,
                label: modeLabel(r.mode),
                sublabel:
                  metric === 'value_usd' ? `${r.value_share_pct}% of value` : metric === 'weight_t' && r.weight_share_pct !== null ? `${r.weight_share_pct}% of weight` : undefined,
                valueText: r[metric] === null ? 'No weight data' : m.fmt(r[metric]),
                segments: [{ key: r.mode, value: r[metric] ?? 0, color: `var(--mode-${r.mode})`, name: m.label, display: m.fmt(r[metric]) }],
              }))}
            />
          </ChartFrame>
        );
      }}
    </AsyncBlock>
  );
}

// ── Foreign vs U.S. mainland ─────────────────────────────────────────
function ByScope({ filters, filterKey, enabled }) {
  const [metric, setMetric] = useState('value_usd');
  const fmt = fmtFor(metric);
  const res = useApi((signal) => api.byScope(filters, { signal }), [filterKey], { enabled, track: 'comparison', trackKey: filterKey });
  return (
    <AsyncBlock result={res} label="the foreign and mainland comparison" isEmpty={(d) => d.rows.every((r) => r.flows === 0)} empty="No trade matches these filters.">
      {(d) => {
        const rows = d.rows.filter((r) => d.coverage[r.scope]);
        const key = (dir) => (metric === 'weight_t' ? `${dir}_weight_t` : `${dir}_value_usd`);
        const max = Math.max(1, ...rows.flatMap((r) => [r[key('import')], r[key('export')]]));
        return (
          <ChartFrame
            title={`${metric === 'weight_t' ? 'Weight' : 'Value'}: trade with foreign countries and with the U.S. mainland`}
            description={[
              'Imports are goods arriving in Puerto Rico; exports are goods leaving it.',
              ...partialCoverageNotes(d.coverage, filters.scope, filters.start, filters.end),
            ].join(' ')}
            controls={<Segmented label="Metric" value={metric} options={WEIGHT_OR_VALUE} onChange={setMetric} />}
            legend={
              <ul className="legend">
                <li>
                  <span className="swatch swatch--import" aria-hidden="true" />
                  Imports to Puerto Rico
                </li>
                <li>
                  <span className="swatch swatch--export" aria-hidden="true" />
                  Exports from Puerto Rico
                </li>
              </ul>
            }
            table={
              <DataTable
                caption="Trade with foreign countries and with the U.S. mainland"
                rowKey={(r) => r.scope}
                rows={rows}
                columns={[
                  { key: 'name', label: 'Trade with' },
                  { key: 'iw', label: 'Imports (t)', numeric: true, render: (r) => formatInt(r.import_weight_t) },
                  { key: 'ew', label: 'Exports (t)', numeric: true, render: (r) => formatInt(r.export_weight_t) },
                  { key: 'iv', label: 'Imports (USD)', numeric: true, render: (r) => formatInt(r.import_value_usd) },
                  { key: 'ev', label: 'Exports (USD)', numeric: true, render: (r) => formatInt(r.export_value_usd) },
                ]}
              />
            }
          >
            <div className="period-groups">
              {rows.map((r) => (
                <div key={r.scope} className="period-group">
                  <div className="period-group__head">
                    <span>{SCOPE_LABELS[r.scope]}</span>
                    <span className="period-group__change">{fmt(r[metric])} total</span>
                  </div>
                  <BarRows
                    max={max}
                    ariaLabel={`${SCOPE_LABELS[r.scope]}: imports ${fmt(r[key('import')])}, exports ${fmt(r[key('export')])}`}
                    rows={['import', 'export'].map((dir) => ({
                      key: dir,
                      label: dir === 'import' ? 'Imports' : 'Exports',
                      valueText: fmt(r[key(dir)]),
                      segments: [{ key: dir, value: r[key(dir)], color: `var(--dir-${dir})`, name: dir === 'import' ? 'Imports' : 'Exports', display: fmt(r[key(dir)]) }],
                    }))}
                  />
                </div>
              ))}
            </div>
          </ChartFrame>
        );
      }}
    </AsyncBlock>
  );
}

// ── Versus previous period ───────────────────────────────────────────
function PeriodOverPeriod({ filters, filterKey, enabled }) {
  const [metric, setMetric] = useState('value_usd');
  const fmt = fmtFor(metric);
  const res = useApi((signal) => api.periodOverPeriod(filters, { signal }), [filterKey], { enabled, track: 'comparison', trackKey: filterKey });
  return (
    <AsyncBlock result={res} label="the period comparison">
      {(d) => {
        const rows = d.rows.filter((r) => filters.modes.includes(r.mode) && r[metric].current !== null);
        const cur = d.period.current;
        const prev = d.period.previous;
        const max = Math.max(1, ...rows.flatMap((r) => [r[metric].current ?? 0, r[metric].previous ?? 0]));
        const periodText = `${formatMonthRange(cur.start, cur.end)} compared with ${formatMonthRange(prev.start, prev.end)}`;
        if (!d.period.previous_has_data) {
          return (
            <div className="empty-note">
              <p>
                <strong>No comparison for this selection.</strong> {noComparisonReason(d.period, d.coverage)}
              </p>
              <p>Choose "Foreign countries" under Trade with, or pick a later period, to compare with the period before.</p>
            </div>
          );
        }
        return (
          <ChartFrame
            title={`${metric === 'weight_t' ? 'Weight' : 'Value'}: this period versus the one before`}
            description={periodText}
            controls={<Segmented label="Metric" value={metric} options={WEIGHT_OR_VALUE} onChange={setMetric} />}
            legend={
              <ul className="legend">
                <li>
                  <span className="swatch swatch--previous" aria-hidden="true" />
                  Previous period
                </li>
                <li>
                  <span className="swatch swatch--modes" aria-hidden="true" />
                  Selected period (mode color)
                </li>
              </ul>
            }
            table={
              <DataTable
                caption="This period versus the previous period"
                rowKey={(r) => r.mode}
                rows={rows}
                columns={[
                  { key: 'mode', label: 'Mode', render: (r) => modeLabel(r.mode) },
                  { key: 'prev', label: 'Previous', numeric: true, render: (r) => fmt(r[metric].previous) },
                  { key: 'cur', label: 'Selected', numeric: true, render: (r) => fmt(r[metric].current) },
                  { key: 'chg', label: 'Change', numeric: true, render: (r) => fmt(r[metric].change) },
                  { key: 'pct', label: 'Change (%)', numeric: true, render: (r) => formatChange(r[metric].change_pct) ?? '—' },
                ]}
              />
            }
          >
            <div className="period-groups">
              {rows.map((r) => (
                <div key={r.mode} className="period-group">
                  <div className="period-group__head">
                    <span>{modeLabel(r.mode)}</span>
                    <span className="period-group__change">{formatChange(r[metric].change_pct) ?? 'No comparison'}</span>
                  </div>
                  <BarRows
                    max={max}
                    ariaLabel={`${modeLabel(r.mode)}: previous ${fmt(r[metric].previous)}, selected ${fmt(r[metric].current)}`}
                    rows={[
                      { key: 'prev', label: 'Previous', valueText: fmt(r[metric].previous), segments: [{ key: 'p', value: r[metric].previous ?? 0, color: 'var(--previous)', name: 'Previous', display: fmt(r[metric].previous) }] },
                      { key: 'cur', label: 'Selected', valueText: fmt(r[metric].current), segments: [{ key: 'c', value: r[metric].current ?? 0, color: `var(--mode-${r.mode})`, name: 'Selected', display: fmt(r[metric].current) }] },
                    ]}
                  />
                </div>
              ))}
            </div>
          </ChartFrame>
        );
      }}
    </AsyncBlock>
  );
}

// ── Ports / partners ────────────────────────────────────────
function Ranked({ filters, filterKey, enabled, kind }) {
  const [metric, setMetric] = useState('weight_t');
  const fmt = fmtFor(metric);
  const byKey = metric === 'weight_t' ? 'weight_by_mode' : 'value_by_mode';
  const isPorts = kind === 'ports';
  const fetcher = (signal) => (isPorts ? api.byPort : api.byPartner)(filters, { limit: isPorts ? 11 : 12, metric }, { signal });
  const res = useApi(fetcher, [filterKey, metric, kind], { enabled, track: 'comparison', trackKey: filterKey });
  const noun = isPorts ? 'ports' : 'partners';
  const modes = metric === 'weight_t' ? filters.modes.filter((m) => m !== 'other') : filters.modes;
  return (
    <AsyncBlock result={res} label={`the ${noun}`} isEmpty={(d) => d.rows.length === 0} empty="No trade matches these filters.">
      {(d) => (
        <ChartFrame
          title={isPorts ? 'Puerto Rico ports' : `Top ${d.rows.length} of ${d.total_rows} trading partners`}
          description={`Ranked by ${metric === 'weight_t' ? 'weight' : 'value'}, imports plus exports. ${d.rows[0]?.name ?? ''} ranks first.`}
          controls={<Segmented label="Rank by" value={metric} options={WEIGHT_OR_VALUE} onChange={setMetric} />}
          legend={<ModeLegend modes={modes} />}
          table={
            <DataTable
              caption={`${noun} ranked by ${metric === 'weight_t' ? 'weight' : 'value'}`}
              rowKey={(r) => r.id}
              rows={d.rows}
              columns={[
                { key: 'name', label: isPorts ? 'Port' : 'Partner' },
                { key: 'import_weight_t', label: 'Imports (t)', numeric: true, render: (r) => formatInt(r.import_weight_t) },
                { key: 'export_weight_t', label: 'Exports (t)', numeric: true, render: (r) => formatInt(r.export_weight_t) },
                { key: 'import_value_usd', label: 'Imports (USD)', numeric: true, render: (r) => formatInt(r.import_value_usd) },
                { key: 'export_value_usd', label: 'Exports (USD)', numeric: true, render: (r) => formatInt(r.export_value_usd) },
              ]}
            />
          }
        >
          <BarRows
            ariaLabel={`${noun} ranked by ${metric === 'weight_t' ? 'weight' : 'value'}, stacked by mode`}
            rows={d.rows.map((r) => ({
              key: r.id,
              label: r.name,
              sublabel: isPorts
                ? PORT_KIND_LABELS[r.kind]
                : `${r.partner_type === 'us_district' ? 'U.S. district. ' : ''}Imports ${fmt(metric === 'weight_t' ? r.import_weight_t : r.import_value_usd)}, exports ${fmt(metric === 'weight_t' ? r.export_weight_t : r.export_value_usd)}`,
              valueText: fmt(r[metric]),
              segments: modes.map((m) => ({ key: m, value: r[byKey][m], color: `var(--mode-${m})`, name: modeLabel(m), display: fmt(r[byKey][m]) })),
            }))}
          />
        </ChartFrame>
      )}
    </AsyncBlock>
  );
}

// ── Over time ────────────────────────────────────────────────────────
function OverTime({ filters, filterKey, enabled }) {
  const [granularity, setGranularity] = useState('month');
  const [metric, setMetric] = useState('weight');
  const res = useApi((signal) => api.timeseries(filters, { granularity, metric }, { signal }), [filterKey, granularity, metric], {
    enabled,
    track: 'comparison',
    trackKey: filterKey,
  });
  const fmt = metric === 'value' ? formatUSD : formatTonnes;
  const modes = metric === 'weight' ? filters.modes.filter((m) => m !== 'other') : filters.modes;
  return (
    <AsyncBlock result={res} label="the time series" isEmpty={(d) => d.series.length === 0} empty="No trade matches these filters.">
      {(d) => (
        <ChartFrame
          title={`${metric === 'value' ? 'Value' : 'Weight'} per ${granularity}`}
          description={[
            'Each mode has its own scale, so compare the shape of the lines rather than their height.',
            metric === 'weight' && filters.modes.includes('other') ? '"Other" has no weight data, so it only appears under Value.' : '',
            ...partialCoverageNotes(d.coverage, filters.scope, filters.start, filters.end),
          ].filter(Boolean).join(' ')}
          controls={
            <>
              <Segmented label="Metric" value={metric} options={[{ value: 'weight', label: 'Weight' }, { value: 'value', label: 'Value' }]} onChange={setMetric} />
              <Segmented label="Time step" value={granularity} options={[{ value: 'month', label: 'Monthly' }, { value: 'quarter', label: 'Quarterly' }]} onChange={setGranularity} />
            </>
          }
          table={
            <DataTable
              caption={`${metric} per ${granularity} by mode`}
              rowKey={(r) => r.period}
              rows={d.series}
              columns={[{ key: 'period', label: 'Period' }, ...modes.map((m) => ({ key: m, label: modeLabel(m), numeric: true, render: (r) => formatInt(r[m]) }))]}
            />
          }
        >
          {modes.length ? (
            <SmallMultiples
              series={d.series}
              modes={modes}
              formatY={fmt}
              formatTick={metric === 'value' ? (v) => `$${tickCompact.format(v)}` : undefined}
              metricLabel={metric === 'value' ? 'Value' : 'Weight'}
            />
          ) : (
            <p className="empty-note">"Other" trade has no weight data. Switch the metric to Value.</p>
          )}
        </ChartFrame>
      )}
    </AsyncBlock>
  );
}

