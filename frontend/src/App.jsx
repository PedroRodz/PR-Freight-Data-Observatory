import { api } from './api/endpoints.js';
import { AppHeader } from './components/AppHeader.jsx';
import { ComparisonPanel } from './components/ComparisonPanel.jsx';
import { FilterPanel } from './components/FilterPanel.jsx';
import { FlowsTable } from './components/FlowsTable.jsx';
import { FreightMap } from './components/FreightMap.jsx';
import { InsightsPanel } from './components/InsightsPanel.jsx';
import { KpiStrip } from './components/KpiStrip.jsx';
import { ProvenancePanel } from './components/ProvenancePanel.jsx';
import { useApi } from './hooks/useApi.js';
import { useDebounced, useUrlFilters } from './hooks/useUrlFilters.js';
import { filtersToApiParams, validateFilters } from './lib/filters.js';

export default function App() {
  const [filters, setFilters, resetFilters] = useUrlFilters();

  // Short debounce, so changing several selects quickly sends one round of requests.
  const applied = useDebounced(filters, 150);
  const validationError = validateFilters(applied);
  const enabled = !validationError;
  const filterKey = JSON.stringify(filtersToApiParams(applied));

  // Reference data for the filter lists: loaded once
  const meta = useApi((signal) => api.meta({ signal }), []);
  const ports = useApi((signal) => api.ports({ signal }), []);
  const partners = useApi((signal) => api.partners({ signal }), []);

  const panelProps = { filters: applied, filterKey, enabled };

  return (
    <>
      <a className="skip-link" href="#main">
        Skip to dashboard
      </a>
      <AppHeader meta={meta.data} metaError={meta.status === 'error' ? meta.error : null} />
      <div className="layout">
        <FilterPanel
          filters={filters}
          setFilters={setFilters}
          resetFilters={resetFilters}
          meta={meta.data}
          ports={ports.data}
          partners={partners.data}
          validationError={validationError}
        />
        <main id="main" className="main" tabIndex={-1}>
          <KpiStrip {...panelProps} />
          <FreightMap {...panelProps} onSelectPort={(portId) => setFilters({ portId })} onSelectPartner={(partner) => setFilters({ partner })} />
          <InsightsPanel {...panelProps} />
          <ComparisonPanel {...panelProps} />
          <FlowsTable {...panelProps} />
          <ProvenancePanel />
        </main>
      </div>
    </>
  );
}
