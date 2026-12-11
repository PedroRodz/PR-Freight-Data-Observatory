import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import axe from 'axe-core';
import { describe, expect, it, vi } from 'vitest';
import App from '../App.jsx';
import { DEFAULT_FILTERS } from '../lib/filters.js';
import { FIXTURES, mockFetch } from '../test/fixtures.js';
import { FilterPanel } from './FilterPanel.jsx';
import { FreightMap, LaneCard } from './FreightMap.jsx';
import { InsightsPanel } from './InsightsPanel.jsx';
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

describe('InsightsPanel', () => {
  it('shows what changed, patterns and partner groups, each sentence as the server wrote it', async () => {
    mockFetch();
    render(<InsightsPanel {...panelProps} />);
    expect(await screen.findByText(/up 20\.0% from \$1\.0 billion/)).toBeInTheDocument();
    expect(screen.getByText(/Trade with Colombia grew \$200\.0 million/)).toBeInTheDocument();
    expect(screen.getByText(/The busiest month was June 2025/)).toBeInTheDocument();
    expect(screen.getByText(/fall into 2 groups/)).toBeInTheDocument();
    expect(screen.getByText(/Group 1: 12 partners/)).toBeInTheDocument();
    expect(screen.getByText(/describe what changed, not why/)).toBeInTheDocument();
  });

  it('says why no groups are shown when the agent found none', async () => {
    mockFetch({ override: { '/api/v1/insights': { ...FIXTURES['/api/v1/insights'], findings: [], groups_status: 'too few partners (3) to group; at least 8 are needed' } } });
    render(<InsightsPanel {...panelProps} />);
    expect(await screen.findByText(/nothing to report/i)).toBeInTheDocument();
    expect(screen.getByText(/No groups shown: too few partners/)).toBeInTheDocument();
  });

  it('shows an error with retry when the agent fails', async () => {
    mockFetch({ fail: { '/api/v1/insights': 503 } });
    render(<InsightsPanel {...panelProps} />);
    expect(await screen.findByRole('alert')).toHaveTextContent(/Couldn't load insights/);
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument();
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

const paths = (fetchMock) => fetchMock.mock.calls.map(([u]) => new URL(u, 'http://localhost').pathname);

describe('FreightMap', () => {
  const props = { filterKey: 'k', enabled: true, onSelectPort: () => {}, onSelectPartner: () => {} };
  const requests = (fetchMock) => fetchMock.mock.calls.map(([u]) => new URL(u, 'http://localhost'));
  const modesOf = (fetchMock, path) => requests(fetchMock).filter((u) => u.pathname === path).map((u) => u.searchParams.get('modes'));

  it('draws sea trade as lanes and air and other trade as direct lines, together', async () => {
    const fetchMock = mockFetch();
    render(<FreightMap filters={DEFAULT_FILTERS} {...props} />);
    await waitFor(() => expect(paths(fetchMock)).toContain('/api/v1/map/lanes'));
    await waitFor(() => expect(paths(fetchMock)).toContain('/api/v1/map/routes'));
    // Direct lines and partner circles leave sea trade out, so nothing is counted twice.
    expect(new Set(modesOf(fetchMock, '/api/v1/map/routes'))).toEqual(new Set(['aerial,other']));
    expect(new Set(modesOf(fetchMock, '/api/v1/map/partners'))).toEqual(new Set(['aerial,other']));
    expect(screen.getByText(/Sea lanes are modeled, not tracked/)).toBeInTheDocument();
    expect(screen.getByText(/Air and other trade is drawn as straight lines/)).toBeInTheDocument();
    expect(screen.queryByRole('radio', { name: 'Direct lines' })).not.toBeInTheDocument();
  });

  it('only sea trade: lanes, no direct lines', async () => {
    const fetchMock = mockFetch();
    render(<FreightMap filters={{ ...DEFAULT_FILTERS, modes: ['maritime'] }} {...props} />);
    await waitFor(() => expect(paths(fetchMock)).toContain('/api/v1/map/lanes'));
    expect(paths(fetchMock)).not.toContain('/api/v1/map/routes');
    expect(paths(fetchMock)).not.toContain('/api/v1/map/partners');
  });

  it('only air trade: direct lines, no lanes', async () => {
    const fetchMock = mockFetch();
    render(<FreightMap filters={{ ...DEFAULT_FILTERS, modes: ['aerial'] }} {...props} />);
    await waitFor(() => expect(paths(fetchMock)).toContain('/api/v1/map/routes'));
    expect(paths(fetchMock)).not.toContain('/api/v1/map/lanes');
    expect(new Set(modesOf(fetchMock, '/api/v1/map/routes'))).toEqual(new Set(['aerial']));
    expect(screen.queryByText(/Sea lanes are modeled/)).not.toBeInTheDocument();
  });
});

describe('LaneCard', () => {
  const res = { status: 'success', data: FIXTURES['/api/v1/map/lanes/20'], retry: () => {} };

  it('lists every partner on the segment and highlights one on click', async () => {
    const onHighlight = vi.fn();
    render(<LaneCard res={res} highlighted={null} onHighlight={onHighlight} onFilterPartner={() => {}} onClose={() => {}} />);
    const list = screen.getByRole('list', { name: /Partners on this segment/ });
    expect(within(list).getAllByRole('listitem')).toHaveLength(2);
    expect(screen.getByText(/shared by 2 partners/)).toBeInTheDocument();
    expect(screen.getByText(/30% · from Rotterdam \(another country\)/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /Netherlands/ }));
    expect(onHighlight).toHaveBeenCalledWith('NL');
  });

  it('offers to filter to the highlighted partner', async () => {
    const onFilter = vi.fn();
    render(<LaneCard res={res} highlighted="CH" onHighlight={() => {}} onFilterPartner={onFilter} onClose={() => {}} />);
    const list = screen.getByRole('list', { name: /Partners on this segment/ });
    expect(within(list).getByRole('button', { name: /Switzerland/ })).toHaveAttribute('aria-pressed', 'true');
    await userEvent.click(screen.getByRole('button', { name: 'Filter to Switzerland' }));
    expect(onFilter).toHaveBeenCalledWith('CH');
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

  it('keeps every other panel working when the smart agent fails (graceful degradation)', async () => {
    mockFetch({ fail: { '/api/v1/insights': 503 } });
    render(<App />);
    expect(await screen.findByText('$34.2B')).toBeInTheDocument();                       // indicators still load
    expect(await screen.findByText(/Air carries 0\.3% of the weight/)).toBeInTheDocument();   // comparisons too
    expect(await screen.findByText(/Couldn't load insights/)).toBeInTheDocument();       // and only insights reports the failure
  });

  it('has no automatically detectable accessibility violations', async () => {
    mockFetch();
    const { container } = render(<App />);
    await screen.findByText('$34.2B');
    await screen.findByText(/Air carries 0\.3% of the weight/);
    await screen.findByText(/No records match these filters/);
    await screen.findByText(/Group 1: 12 partners/);
    // color-contrast needs real layout, which jsdom doesn't do; it is checked in the browser instead.
    const results = await axe.run(container, { rules: { 'color-contrast': { enabled: false } } });
    expect(results.violations.map((v) => `${v.id}: ${v.nodes.length} node(s)`)).toEqual([]);
  });
});
