import { useId, useMemo, useState } from 'react';
import { ALL_MODES, DIRECTIONS, activeFilterCount, periodPresets } from '../lib/filters.js';
import { formatMonthRange, formatPeriodLabel } from '../lib/format.js';
import { DIRECTION_LABELS, MODE_META, PORT_KIND_LABELS, SCOPE_LABELS } from '../lib/modes.js';

/**
 * Dynamic filters. Every control is a native form element (radio, checkbox, select), so keyboard
 * and screen-reader support come for free. Changes apply immediately; there is no "Apply" button.
 */
export function FilterPanel({ filters, setFilters, resetFilters, meta, ports, partners, validationError }) {
  const id = useId();
  const [open, setOpen] = useState(false); // only matters on small screens
  const months = meta?.dataset.months ?? [];
  const coverage = meta?.coverage ?? {};
  const presets = useMemo(() => periodPresets(months), [months]);
  const count = activeFilterCount(filters);

  const toggleMode = (m) => {
    const next = filters.modes.includes(m) ? filters.modes.filter((x) => x !== m) : [...filters.modes, m];
    setFilters({ modes: ALL_MODES.filter((x) => next.includes(x)) });
  };

  // Changing "Trade with" clears a port/partner that can't exist in the new scope
  const setScope = (scope) => {
    const patch = { scope };
    const partner = partners?.find((p) => p.partner_id === filters.partner);
    if (scope === 'international' && (filters.portId === 'PR-ALL' || partner?.type === 'us_district')) Object.assign(patch, { portId: '', partner: '' });
    if (scope === 'domestic' && ((filters.portId && filters.portId !== 'PR-ALL') || partner?.type === 'country')) Object.assign(patch, { portId: '', partner: '' });
    setFilters(patch);
  };

  const portGroups = useMemo(() => {
    const g = {};
    (ports ?? []).forEach((p) => (g[p.kind] ??= []).push(p));
    return g;
  }, [ports]);

  const partnerGroups = useMemo(
    () => [
      { label: 'U.S. mainland (customs districts)', type: 'us_district' },
      { label: 'Countries', type: 'country' },
    ]
      .filter((g) => !filters.scope || (filters.scope === 'domestic') === (g.type === 'us_district'))
      .map((g) => ({ ...g, list: (partners ?? []).filter((p) => p.type === g.type) }))
      .filter((g) => g.list.length),
    [partners, filters.scope],
  );

  const scopeOptions = [
    { value: '', label: 'All trade' },
    ...['international', 'domestic'].filter((sc) => coverage[sc]).map((sc) => ({ value: sc, label: SCOPE_LABELS[sc] })),
  ];

  return (
    <aside className={open ? 'filters is-open' : 'filters'} aria-labelledby={`${id}-h`}>
      <div className="filters__bar">
        <h2 id={`${id}-h`}>Filters</h2>
        <button type="button" className="btn btn--quiet filters__toggle" aria-expanded={open} aria-controls={`${id}-body`} onClick={() => setOpen((v) => !v)}>
          {open ? 'Hide filters' : `Show filters${count ? ` (${count} active)` : ''}`}
        </button>
      </div>

      <div className="filters__body" id={`${id}-body`}>
        <fieldset className="field">
          <legend>Trade with</legend>
          {scopeOptions.map((o) => (
            <label key={o.value || 'all'} className="check">
              <input type="radio" name={`${id}-scope`} value={o.value} checked={filters.scope === o.value} onChange={() => setScope(o.value)} />
              <span>
                {o.label}
                {o.value && coverage[o.value] && <span className="field__aside">{formatMonthRange(coverage[o.value].start, coverage[o.value].end)}</span>}
              </span>
            </label>
          ))}
        </fieldset>

        <fieldset className="field">
          <legend>Transport mode</legend>
          {ALL_MODES.map((m) => (
            <label key={m} className="check">
              <input type="checkbox" checked={filters.modes.includes(m)} onChange={() => toggleMode(m)} />
              <span className="swatch swatch--line" style={{ background: `var(--mode-${m})` }} aria-hidden="true" />
              {MODE_META[m].long}
            </label>
          ))}
        </fieldset>

        <fieldset className="field">
          <legend>Period</legend>
          <div className="presets" role="group" aria-label="Quick periods">
            {presets.map((p) => {
              const on = filters.start === p.start && filters.end === p.end;
              return (
                <button key={p.id} type="button" className={on ? 'chip is-on' : 'chip'} aria-pressed={on} onClick={() => setFilters({ start: p.start, end: p.end })}>
                  {p.label}
                </button>
              );
            })}
          </div>
          <div className="date-pair">
            <div className="date-pair__item">
              <label htmlFor={`${id}-from`}>From</label>
              <select id={`${id}-from`} value={filters.start} onChange={(e) => setFilters({ start: e.target.value })}>
                {months.map((m) => (
                  <option key={m} value={m}>
                    {formatPeriodLabel(m)}
                  </option>
                ))}
              </select>
            </div>
            <div className="date-pair__item">
              <label htmlFor={`${id}-to`}>To</label>
              <select id={`${id}-to`} value={filters.end} onChange={(e) => setFilters({ end: e.target.value })}>
                {months.map((m) => (
                  <option key={m} value={m}>
                    {formatPeriodLabel(m)}
                  </option>
                ))}
              </select>
            </div>
          </div>
        </fieldset>

        <div className="field">
          <label htmlFor={`${id}-dir`}>Direction</label>
          <select id={`${id}-dir`} value={filters.direction} onChange={(e) => setFilters({ direction: e.target.value })}>
            <option value="">Imports and exports</option>
            {DIRECTIONS.map((d) => (
              <option key={d} value={d}>
                {DIRECTION_LABELS[d]}
              </option>
            ))}
          </select>
        </div>

        <div className="field">
          <label htmlFor={`${id}-port`}>Puerto Rico port</label>
          <select id={`${id}-port`} value={filters.portId} onChange={(e) => setFilters({ portId: e.target.value })}>
            <option value="">All ports</option>
            {Object.entries(portGroups).map(([kind, list]) => (
              <optgroup key={kind} label={kind === 'island' ? 'U.S. mainland trade' : `${PORT_KIND_LABELS[kind] ?? kind}s`}>
                {list.map((p) => (
                  <option key={p.port_id} value={p.port_id}>
                    {p.name}
                    {p.has_trade ? '' : ' (no trade recorded)'}
                  </option>
                ))}
              </optgroup>
            ))}
          </select>
        </div>

        <div className="field">
          <label htmlFor={`${id}-partner`}>Trading partner</label>
          <select id={`${id}-partner`} value={filters.partner} onChange={(e) => setFilters({ partner: e.target.value })}>
            <option value="">All partners</option>
            {partnerGroups.map((g) => (
              <optgroup key={g.type} label={g.label}>
                {g.list.map((p) => (
                  <option key={p.partner_id} value={p.partner_id}>
                    {p.name}
                  </option>
                ))}
              </optgroup>
            ))}
          </select>
        </div>

        {validationError && (
          <p className="field__error" role="alert">
            {validationError}
          </p>
        )}

        <button type="button" className="btn btn--secondary" onClick={resetFilters} disabled={count === 0}>
          Reset filters
        </button>

        <p className="field__hint">
          Source: U.S. Census Bureau. Foreign trade: USA Trade Online, port level. U.S. mainland trade: Trade with U.S. Possessions, by mainland
          customs district; the Puerto Rico port is not reported.
        </p>
      </div>
    </aside>
  );
}
