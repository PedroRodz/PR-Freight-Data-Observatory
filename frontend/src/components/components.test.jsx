import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import axe from 'axe-core';
import { describe, expect, it, vi } from 'vitest';
import App from '../App.jsx';
import { DEFAULT_FILTERS } from '../lib/filters.js';
import { FIXTURES, mockFetch } from '../test/fixtures.js';
import { FilterPanel } from './FilterPanel.jsx';
import { KpiStrip } from './KpiStrip.jsx';

const panelProps = { filters: DEFAULT_FILTERS, filterKey: 'k', enabled: true };

describe('KpiStrip', () => {
  it('shows all six indicators with values and change', async () => {
    mockFetch();
    render(<KpiStrip {...panelProps} />);
    expect(await screen.findByText('Freight weight')).toBeInTheDocument();
    expect(screen.getByText('$34.2B')).toBeInTheDocument();
    expect(screen.getAllByRole('term')).toHaveLength(6);
    // change is described in words for screen readers, not only by arrow/color
    expect(screen.getAllByText('up 20 percent from the previous period').length).toBeGreaterThan(0);
    // percentage KPIs change in points
    expect(screen.getByText(/\+0\.5 pts/)).toBeInTheDocument();
  });

  it('shows a clear error with a retry button when the API fails', async () => {
    const fetch = mockFetch({ fail: { '/api/v1/kpis': 503 } });
    render(<KpiStrip {...panelProps} />);
    expect(await screen.findByRole('alert')).toHaveTextContent(/Couldn't load key indicators/);
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
  });

  it('does not call the API while filters are invalid', () => {
    const fetch = mockFetch();
    render(<KpiStrip {...panelProps} enabled={false} />);
    expect(fetch).not.toHaveBeenCalled();
  });
});

describe('FilterPanel', () => {
  const setup = (overrides = {}) => {
    const setFilters = vi.fn();
    render(
      <FilterPanel
        filters={DEFAULT_FILTERS}
        setFilters={setFilters}
        resetFilters={vi.fn()}
        meta={FIXTURES['/api/v1/meta']}
        ports={FIXTURES['/api/v1/ports']}
        partners={FIXTURES['/api/v1/partners']}
        validationError={null}
        {...overrides}
      />,
    );
    return setFilters;
  };

  it('unchecking a mode removes it from the filter', async () => {
    const setFilters = setup();
    await userEvent.click(screen.getByRole('checkbox', { name: /Maritime/ }));
    expect(setFilters).toHaveBeenCalledWith({ modes: ['aerial', 'other'] });
  });

  it('period presets set both months', async () => {
    const setFilters = setup();
    await userEvent.click(screen.getByRole('button', { name: '2024' }));
    expect(setFilters).toHaveBeenCalledWith({ start: '2024-01', end: '2024-12' });
  });

  it('month selects offer every month in the data', () => {
    setup();
    const from = screen.getByLabelText('From');
    expect(within(from).getAllByRole('option')).toHaveLength(24);
    expect(within(from).getByRole('option', { name: 'Mar 2025' })).toBeInTheDocument();
  });

  it('lists ports grouped by kind and marks ports without trade', () => {
    setup();
    const select = screen.getByLabelText('Puerto Rico port');
    expect(within(select).getByRole('group', { name: 'Seaports' })).toBeInTheDocument();
    expect(within(select).getByRole('option', { name: 'Jobos (no trade recorded)' })).toBeInTheDocument();
  });

  it('choosing a partner sets its id (country ISO code or U.S. district)', async () => {
    const setFilters = setup();
    await userEvent.selectOptions(screen.getByLabelText('Trading partner'), 'Colombia');
    expect(setFilters).toHaveBeenCalledWith({ partner: 'CO' });
    await userEvent.selectOptions(screen.getByLabelText('Trading partner'), 'Tampa, FL');
    expect(setFilters).toHaveBeenCalledWith({ partner: 'US-18' });
  });

  it('"Trade with" switches between all, foreign and U.S. mainland trade', async () => {
    const setFilters = setup();
    expect(screen.getByRole('radio', { name: /All trade/ })).toBeChecked();
    await userEvent.click(screen.getByRole('radio', { name: /U\.S\. mainland/ }));
    expect(setFilters).toHaveBeenCalledWith({ scope: 'domestic' });
  });

  it('switching to foreign trade clears a mainland partner', async () => {
    const setFilters = setup({ filters: { ...DEFAULT_FILTERS, partner: 'US-18' } });
    await userEvent.click(screen.getByRole('radio', { name: /Foreign countries/ }));
    expect(setFilters).toHaveBeenCalledWith({ scope: 'international', portId: '', partner: '' });
  });

  it('only lists partners that fit the chosen scope', () => {
    setup({ filters: { ...DEFAULT_FILTERS, scope: 'domestic' } });
    const select = screen.getByLabelText('Trading partner');
    expect(within(select).getByRole('option', { name: 'Tampa, FL' })).toBeInTheDocument();
    expect(within(select).queryByRole('option', { name: 'Colombia' })).toBeNull();
  });

  it('shows validation errors inline', () => {
    setup({ validationError: 'Select at least one transport mode.' });
    expect(screen.getByRole('alert')).toHaveTextContent(/Select at least one transport mode\./);
  });
});

describe('App', () => {
  it('loads every panel from the API and syncs filters to the URL', async () => {
    mockFetch();
    render(<App />);
    expect(await screen.findByText('$34.2B')).toBeInTheDocument();
    expect(await screen.findByText(/Air carries 0\.3% of the weight/)).toBeInTheDocument();
    expect(await screen.findByText(/No records match these filters/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('checkbox', { name: /Aerial/ }));
    await waitFor(() => expect(window.location.search).toBe('?modes=maritime%2Cother'));
  });

  it('has no automatically detectable accessibility violations', async () => {
    mockFetch();
    const { container } = render(<App />);
    await screen.findByText('$34.2B');
    await screen.findByText(/Air carries 0\.3% of the weight/);
    await screen.findByText(/No records match these filters/);
    // color-contrast needs real layout, which jsdom doesn't do; it is checked in the browser instead.
    const results = await axe.run(container, { rules: { 'color-contrast': { enabled: false } } });
    expect(results.violations.map((v) => `${v.id}: ${v.nodes.length} node(s)`)).toEqual([]);
  });
});
