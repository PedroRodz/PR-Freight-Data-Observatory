/**
 * Every backend call the frontend makes, in one file. Mirrors docs/API_CONTRACT.md —
 * if an endpoint changes on the backend, this is the only frontend file that should change.
 */
import { apiGet } from './client.js';
import { filtersToApiParams } from '../lib/filters.js';

const V1 = '/api/v1';
const q = (filters, extra = {}) => ({ ...filtersToApiParams(filters), ...extra });

export const api = {
  meta: (opts) => apiGet(`${V1}/meta`, {}, opts),
  ports: (opts) => apiGet(`${V1}/ports`, {}, opts),
  partners: (opts) => apiGet(`${V1}/partners`, {}, opts),
  ingestionReport: (opts) => apiGet(`${V1}/meta/ingestion`, {}, opts),

  mapPorts: (f, opts) => apiGet(`${V1}/map/ports`, q(f), opts),
  mapPartners: (f, opts) => apiGet(`${V1}/map/partners`, q(f), opts),
  mapRoutes: (f, opts) => apiGet(`${V1}/map/routes`, q(f), opts),
  mapLanes: (f, opts) => apiGet(`${V1}/map/lanes`, q(f), opts),
  mapLane: (segmentId, f, opts) => apiGet(`${V1}/map/lanes/${segmentId}`, q(f), opts),

  insights: (f, opts) => apiGet(`${V1}/insights`, q(f), opts),

  kpis: (f, opts) => apiGet(`${V1}/kpis`, q(f), opts),

  byMode: (f, opts) => apiGet(`${V1}/comparisons/by-mode`, q(f), opts),
  byScope: (f, opts) => apiGet(`${V1}/comparisons/by-scope`, q(f), opts),
  periodOverPeriod: (f, opts) => apiGet(`${V1}/comparisons/period-over-period`, q(f), opts),
  byPort: (f, { limit, metric }, opts) => apiGet(`${V1}/comparisons/by-port`, q(f, { limit, metric }), opts),
  byPartner: (f, { limit, metric }, opts) => apiGet(`${V1}/comparisons/by-partner`, q(f, { limit, metric }), opts),
  timeseries: (f, { granularity, metric }, opts) => apiGet(`${V1}/comparisons/timeseries`, q(f, { granularity, metric }), opts),

  flows: (f, { limit, offset, sort }, opts) => apiGet(`${V1}/flows`, q(f, { limit, offset, sort }), opts),
};
