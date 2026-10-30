import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url';
import * as maplibregl from 'maplibre-gl'; // v6 is ESM-only: namespace import, not default
import 'maplibre-gl/dist/maplibre-gl.css';
import { useEffect, useRef, useState } from 'react';
import { api } from '../api/endpoints.js';
import { useApi } from '../hooks/useApi.js';
import { usePrefersDark } from '../hooks/usePrefersDark.js';
import { formatInt, formatTonnes, formatUSD } from '../lib/format.js';
import { MODE_META, PARTNER_TYPE_LABELS, PORT_KIND_LABELS, cssVar } from '../lib/modes.js';
import { Segmented } from './charts/ChartFrame.jsx';
import { Tooltip } from './charts/Tooltip.jsx';

/*
 * Geospatial view (proposal Objective 2): Puerto Rico ports, partner countries (drawn at their
 * center point), and the trade between them. MapLibre GL is the open-source fork of Mapbox GL JS
 * with the same API and no access token.
 *
 * Basemap: free CARTO styles by default; override with VITE_MAP_STYLE_LIGHT / VITE_MAP_STYLE_DARK.
 * If the basemap can't load, the map falls back to a plain background and still draws all data.
 */
const STYLE_LIGHT = import.meta.env?.VITE_MAP_STYLE_LIGHT || 'https://basemaps.cartocdn.com/gl/positron-gl-style/style.json';
const STYLE_DARK = import.meta.env?.VITE_MAP_STYLE_DARK || 'https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json';
const VIEWS = {
  world: [[-125, -40], [145, 62]],
  americas: [[-125, 2], [-55, 50]],
  caribbean: [[-92, 6], [-56, 30]],
  pr: [[-67.4, 17.8], [-65.5, 18.6]],
};
const EMPTY = { type: 'FeatureCollection', features: [] };
maplibregl.setWorkerUrl?.(workerUrl);
const LAYERS = ['ports', 'partners', 'routes'];

const fallbackStyle = () => ({
  version: 8,
  sources: {},
  layers: [{ id: 'background', type: 'background', paint: { 'background-color': cssVar('--map-water') || '#dfe8ee' } }],
});

const parseList = (v) => (Array.isArray(v) ? v : typeof v === 'string' ? JSON.parse(v) : []);

/** MapLibre style expressions: size by weight or by value (square root, so area ~ amount). */
const sizeBy = (metric, stops) => ['interpolate', ['linear'], ['sqrt', ['coalesce', ['get', metric], 0]], ...stops];
const STOPS = {
  routeWidth: { weight_t: [0, 0.8, 30, 1.5, 300, 3.5, 1500, 9], value_usd: [0, 0.8, 3000, 1.5, 30000, 4, 150000, 9] },
  partnerRadius: { weight_t: [0, 3, 100, 6, 1000, 13, 3000, 22], value_usd: [0, 3, 10000, 6, 60000, 12, 200000, 22] },
  portRadius: { weight_t: [0, 4, 300, 7, 2000, 13, 5000, 20], value_usd: [0, 4, 30000, 8, 120000, 14, 250000, 20] },
};

export function FreightMap({ filters, filterKey, enabled, onSelectPort, onSelectPartner }) {
  const containerRef = useRef(null);
  const mapRef = useRef(null);
  const dataRef = useRef({ ports: EMPTY, partners: EMPTY, routes: EMPTY });
  const stateRef = useRef({ metric: 'value_usd', portId: filters.portId, partner: filters.partner });
  const fellBackRef = useRef(false);
  const [metric, setMetric] = useState('value_usd');
  const [basemapFailed, setBasemapFailed] = useState(false);
  const [hover, setHover] = useState(null);
  const [picked, setPicked] = useState(null);
  const dark = usePrefersDark();

  const opts = { enabled, trackKey: filterKey };
  const portsRes = useApi((signal) => api.mapPorts(filters, { signal }), [filterKey], { ...opts, track: 'map-ports' });
  const partnersRes = useApi((signal) => api.mapPartners(filters, { signal }), [filterKey], { ...opts, track: 'map-partners' });
  const routesRes = useApi((signal) => api.mapRoutes(filters, { signal }), [filterKey], { ...opts, track: 'map-routes' });

  // ── Create the map once ───────────────────────────────────────────
  useEffect(() => {
    const map = new maplibregl.Map({
      container: containerRef.current,
      style: dark ? STYLE_DARK : STYLE_LIGHT,
      bounds: VIEWS.world,
      fitBoundsOptions: { padding: 20 },
      attributionControl: { compact: true },
      dragRotate: false,
      pitchWithRotate: false,
      renderWorldCopies: false,
    });
    mapRef.current = map;
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right');
    map.touchZoomRotate.disableRotation();

    let styleReady = false;
    const fallBack = () => {
      if (fellBackRef.current) return;
      fellBackRef.current = true;
      setBasemapFailed(true);
      map.setStyle(fallbackStyle(), { diff: false });
    };
    const timer = setTimeout(() => !styleReady && fallBack(), 7000);
    map.on('error', () => {
      if (!styleReady) fallBack();
    });
    // Fires for the first style AND after every setStyle (theme change / fallback): re-add our layers.
    map.on('style.load', () => {
      styleReady = true;
      addDataLayers(map, dataRef.current, stateRef.current);
    });

    map.on('mousemove', (e) => {
      if (!map.getLayer('ports')) return;
      const [f] = map.queryRenderedFeatures(e.point, { layers: LAYERS });
      map.getCanvas().style.cursor = f && f.layer.id !== 'routes' ? 'pointer' : '';
      setHover(f ? { x: e.point.x, y: e.point.y, layer: f.layer.id, p: f.properties } : null);
    });
    map.on('mouseout', () => setHover(null));
    map.on('click', (e) => {
      if (!map.getLayer('ports')) return;
      const [f] = map.queryRenderedFeatures(e.point, { layers: ['ports', 'partners'] });
      setPicked(f ? { layer: f.layer.id, p: f.properties } : null);
    });

    return () => {
      clearTimeout(timer);
      map.remove();
      mapRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // ── Theme change: swap the basemap; data layers are re-added on style.load ──
  const firstTheme = useRef(true);
  useEffect(() => {
    if (firstTheme.current) {
      firstTheme.current = false;
      return;
    }
    mapRef.current?.setStyle(fellBackRef.current ? fallbackStyle() : dark ? STYLE_DARK : STYLE_LIGHT, { diff: false });
  }, [dark]);

  // ── Push new data into the map ─────────────────────────────────────
  useEffect(() => {
    const updates = { ports: portsRes.data, partners: partnersRes.data, routes: routesRes.data };
    Object.entries(updates).forEach(([name, data]) => {
      if (data) dataRef.current[name] = data;
      mapRef.current?.getSource(name)?.setData(dataRef.current[name]);
    });
  }, [portsRes.data, partnersRes.data, routesRes.data]);

  // ── Size metric and selection highlight ────────────────────────────
  useEffect(() => {
    stateRef.current = { metric, portId: filters.portId, partner: filters.partner };
    const map = mapRef.current;
    if (!map?.getLayer('ports')) return;
    map.setPaintProperty('routes', 'line-width', sizeBy(metric, STOPS.routeWidth[metric]));
    map.setPaintProperty('partners', 'circle-radius', sizeBy(metric, STOPS.partnerRadius[metric]));
    map.setPaintProperty('ports', 'circle-radius', sizeBy(metric, STOPS.portRadius[metric]));
    map.setFilter('selected', selectedFilter(stateRef.current));
    map.setFilter('selected-partner', selectedFilter(stateRef.current));
  }, [metric, filters.portId, filters.partner]);

  const fitTo = (view) => mapRef.current?.fitBounds(VIEWS[view], { padding: 20 });

  const all = [portsRes, partnersRes, routesRes];
  const loading = all.some((r) => r.status === 'loading' || r.status === 'refreshing');
  const failed = all.find((r) => r.status === 'error');
  const nPorts = portsRes.data?.features.length ?? 0;
  const nPartners = partnersRes.data?.features.length ?? 0;
  const unmapped = partnersRes.data?.unmapped_value_usd ?? 0;
  const topRoute = routesRes.data?.features[0]?.properties;

  return (
    <section className="panel map-panel" aria-labelledby="map-h">
      <div className="panel__head">
        <h2 id="map-h">Trade network</h2>
        <div className="map-controls">
          <Segmented
            label="Size lines and circles by"
            value={metric}
            options={[{ value: 'value_usd', label: 'Value' }, { value: 'weight_t', label: 'Weight' }]}
            onChange={setMetric}
          />
          <div className="btn-row" role="group" aria-label="Map view">
            <button type="button" className="btn btn--quiet btn--small" onClick={() => fitTo('pr')}>
              Puerto Rico
            </button>
            <button type="button" className="btn btn--quiet btn--small" onClick={() => fitTo('caribbean')}>
              Caribbean
            </button>
            <button type="button" className="btn btn--quiet btn--small" onClick={() => fitTo('americas')}>
              Americas
            </button>
            <button type="button" className="btn btn--quiet btn--small" onClick={() => fitTo('world')}>
              World
            </button>
          </div>
        </div>
      </div>

      <div className="map-wrap">
        <div
          ref={containerRef}
          className="map"
          role="region"
          aria-label="Interactive trade map. Use arrow keys to pan and plus or minus to zoom. The same data is in the trade records table and the Compare section."
        />

        <p className="sr-only" aria-live="polite">
          {routesRes.data &&
            `Map shows trade between ${nPartners} partners and ${nPorts} Puerto Rico locations.` +
              (topRoute ? ` Largest by value: ${topRoute.partner_name} and ${topRoute.port_name}, ${formatUSD(topRoute.value_usd)} by ${topRoute.mode} freight.` : '')}
        </p>

        {loading && (
          <div className="map-chip" role="status">
            Updating map
          </div>
        )}
        {basemapFailed && !loading && <div className="map-chip map-chip--muted">Base map unavailable. Trade data is still shown.</div>}
        {failed && (
          <div className="map-overlay" role="alert">
            <p>
              <strong>Couldn't load map data.</strong> {failed.error?.userMessage}
            </p>
            <button type="button" className="btn btn--secondary" onClick={() => all.forEach((r) => r.retry())}>
              Try again
            </button>
          </div>
        )}
        {routesRes.data && routesRes.data.features.length === 0 && !loading && (
          <div className="map-overlay">
            <p>No trade matches these filters.</p>
          </div>
        )}

        {hover && (
          <Tooltip x={hover.x} y={hover.y} containerWidth={containerRef.current?.clientWidth}>
            {hover.layer === 'routes' ? (
              <>
                <strong>
                  {hover.p.partner_name} and {hover.p.port_name}
                </strong>
                <div>{MODE_META[hover.p.mode]?.long}</div>
                <div>
                  {formatUSD(hover.p.value_usd)}
                  {hover.p.mode !== 'other' && `, ${formatTonnes(hover.p.weight_t)}`}
                </div>
              </>
            ) : (
              <>
                <strong>{hover.p.name}</strong>
                <div>{hover.layer === 'ports' ? PORT_KIND_LABELS[hover.p.port_kind] : PARTNER_TYPE_LABELS[hover.p.partner_type]}</div>
                <div>
                  {formatUSD(hover.p.value_usd)}, {formatTonnes(hover.p.weight_t)}
                </div>
              </>
            )}
          </Tooltip>
        )}

        {picked && (
          <PlaceCard
            picked={picked}
            selected={picked.layer === 'ports' ? filters.portId === picked.p.id : filters.partner === picked.p.id}
            onClose={() => setPicked(null)}
            onFilter={(on) => (picked.layer === 'ports' ? onSelectPort(on ? picked.p.id : '') : onSelectPartner(on ? picked.p.id : ''))}
          />
        )}

        <div className="map-legend" aria-hidden="true">
          {filters.modes.map((m) => (
            <span key={m}>
              <span className="swatch swatch--line" style={{ background: `var(--mode-${m})` }} />
              {MODE_META[m].label}
            </span>
          ))}
          <span>
            <span className="legend-dot legend-dot--port" /> Puerto Rico
          </span>
          <span>
            <span className="legend-dot legend-dot--country" /> Partner
          </span>
          <span className="map-legend__note">Size shows {metric === 'value_usd' ? 'value' : 'weight'}</span>
        </div>
      </div>
      <p className="map-note">
        Lines join a partner's location (a country's center point, or a U.S. customs district's main city) to a Puerto Rico port. They
        show who trades with whom, not the route ships or planes took. U.S. mainland trade is drawn to the middle of the island because
        the source doesn't say which port it used.
        {unmapped > 0 && ` ${formatUSD(unmapped)} of U.S. mainland trade (low-value and mail shipments) has no mainland location and isn't drawn.`}
      </p>
    </section>
  );
}

function PlaceCard({ picked, selected, onClose, onFilter }) {
  const p = picked.p;
  const isPort = picked.layer === 'ports';
  return (
    <div className="node-card" role="dialog" aria-label={p.name}>
      <button type="button" className="node-card__close" aria-label="Close" onClick={onClose}>
        ×
      </button>
      <h3>{p.name}</h3>
      <p className="node-card__sub">{isPort ? (p.port_kind === 'island' ? 'U.S. mainland trade, Puerto Rico port not reported' : `${PORT_KIND_LABELS[p.port_kind]}, Puerto Rico`) : PARTNER_TYPE_LABELS[p.partner_type]}</p>
      <dl className="node-card__stats">
        <div>
          <dt>Imports</dt>
          <dd>{formatTonnes(p.import_weight_t)}</dd>
        </div>
        <div>
          <dt>Exports</dt>
          <dd>{formatTonnes(p.export_weight_t)}</dd>
        </div>
        <div>
          <dt>Value</dt>
          <dd>{formatUSD(p.value_usd)}</dd>
        </div>
      </dl>
      <p className="node-card__sub">
        {isPort
          ? `${formatInt(p.partners)} partners. Modes: ${parseList(p.modes).map((m) => MODE_META[m]?.label).join(', ')}`
          : p.partner_type === 'us_district'
            ? 'Trade with Puerto Rico as a whole (port not reported)'
            : `Trades through ${formatInt(p.ports)} Puerto Rico port${p.ports === 1 ? '' : 's'}`}
      </p>
      {selected ? (
        <button type="button" className="btn btn--secondary btn--small" onClick={() => onFilter(false)}>
          Show all {isPort ? 'ports' : 'partners'}
        </button>
      ) : (
        <button type="button" className="btn btn--primary btn--small" onClick={() => onFilter(true)}>
          Filter to this {isPort ? 'port' : 'partner'}
        </button>
      )}
    </div>
  );
}

function selectedFilter({ portId, partner }) {
  return ['any', ['all', ['==', ['get', 'kind'], 'port'], ['==', ['get', 'id'], portId || '']], ['all', ['==', ['get', 'kind'], 'partner'], ['==', ['get', 'id'], partner || '']]];
}

function addDataLayers(map, data, { metric, portId, partner }) {
  if (map.getSource('routes')) return;
  const color = (m) => cssVar(`--mode-${m}`);
  Object.entries(data).forEach(([name, fc]) => map.addSource(name, { type: 'geojson', data: fc }));
  map.addLayer({
    id: 'routes',
    type: 'line',
    source: 'routes',
    layout: { 'line-cap': 'round' },
    paint: {
      'line-color': ['match', ['get', 'mode'], 'maritime', color('maritime'), 'aerial', color('aerial'), 'other', color('other'), '#888'],
      'line-width': sizeBy(metric, STOPS.routeWidth[metric]),
      'line-opacity': 0.55,
    },
  });
  map.addLayer({
    id: 'partners',
    type: 'circle',
    source: 'partners',
    paint: {
      'circle-radius': sizeBy(metric, STOPS.partnerRadius[metric]),
      'circle-color': cssVar('--map-country'),
      'circle-opacity': 0.85,
      'circle-stroke-color': cssVar('--panel'),
      'circle-stroke-width': 1.5,
    },
  });
  map.addLayer({
    id: 'ports',
    type: 'circle',
    source: 'ports',
    paint: {
      'circle-radius': sizeBy(metric, STOPS.portRadius[metric]),
      'circle-color': cssVar('--map-node'),
      'circle-stroke-color': cssVar('--panel'),
      'circle-stroke-width': 2,
    },
  });
  // A ring around the selected port / partner (same filter on both point layers)
  ['ports', 'partners'].forEach((src) =>
    map.addLayer({
      id: src === 'ports' ? 'selected' : 'selected-partner',
      type: 'circle',
      source: src,
      filter: selectedFilter({ portId, partner }),
      paint: { 'circle-radius': 14, 'circle-color': 'rgba(0,0,0,0)', 'circle-stroke-color': cssVar('--accent'), 'circle-stroke-width': 3 },
    }),
  );
}
