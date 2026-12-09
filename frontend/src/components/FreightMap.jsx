import * as maplibregl from 'maplibre-gl'; // v6 is ESM-only: namespace import, not default
import 'maplibre-gl/dist/maplibre-gl.css';
// MapLibre draws in a background web worker loaded from its own file. By default it looks for that
// file next to its own code, but a production build bundles MapLibre into our JS and the worker
// file is left behind. `?url` makes Vite copy the worker into the build and give us its address.
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url';
import { useEffect, useRef, useState } from 'react';
import { api } from '../api/endpoints.js';
import { useApi } from '../hooks/useApi.js';
import { usePrefersDark } from '../hooks/usePrefersDark.js';
import { formatInt, formatTonnes, formatUSD } from '../lib/format.js';
import { MODE_META, PARTNER_TYPE_LABELS, PORT_KIND_LABELS, cssVar } from '../lib/modes.js';
import { Segmented } from './charts/ChartFrame.jsx';
import { Tooltip } from './charts/Tooltip.jsx';

/*
 * Geospatial view (proposal Objective 2): Puerto Rico ports, trading partners, and the trade
 * between them. MapLibre GL is the open-source fork of Mapbox GL JS, with no access token.
 *
 * How each transport mode is drawn (the Transport mode filter decides which are shown):
 *   - Maritime: along MODELED sea lanes on a shared network, so routes going the same way merge
 *     into trunks. Starts at each partner's departure port. Click a segment for its partners.
 *   - Aerial and other: one straight line per partner, port and mode, from the partner's center
 *     point. ('Other' has no known mode, so a sea route would be a guess.)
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

const HOVER_LAYERS = ['ports', 'departures', 'partners', 'lanes', 'routes'];
const CLICK_LAYERS = ['ports', 'departures', 'partners', 'lanes'];

// How long the basemap may take before the plain background is shown, and how often to try again.
const BASEMAP_TIMEOUT_MS = 15000;
const BASEMAP_RETRY_MS = 10000;
const BASEMAP_RETRIES = 6;

const fallbackStyle = () => ({
  version: 8,
  sources: {},
  layers: [{ id: 'background', type: 'background', paint: { 'background-color': cssVar('--map-water') || '#dfe8ee' } }],
});

/** 'Air and other', 'Air' or 'Other': how the non-sea modes are named in sentences. */
const directNoun = (modes) => {
  const t = modes.map((m) => (m === 'aerial' ? 'air' : 'other')).join(' and ');
  return t.charAt(0).toUpperCase() + t.slice(1);
};

const parseList = (v) => (Array.isArray(v) ? v : typeof v === 'string' ? JSON.parse(v) : []);

/** MapLibre style expressions: size by weight or by value (square root, so area ~ amount). */
const sizeBy = (metric, stops) => ['interpolate', ['linear'], ['sqrt', ['coalesce', ['get', metric], 0]], ...stops];
const STOPS = {
  routeWidth: { weight_t: [0, 0.8, 30, 1.5, 300, 3.5, 1500, 9], value_usd: [0, 0.8, 3000, 1.5, 30000, 4, 150000, 9] },
  // Sea lane trunks carry far more than any single route: $60B+ and 15M+ tonnes a year near Puerto Rico.
  laneWidth: { weight_t: [0, 1, 100, 2, 700, 4.5, 2000, 9, 4000, 15], value_usd: [0, 1, 10000, 2, 50000, 4.5, 150000, 9, 260000, 15] },
  partnerRadius: { weight_t: [0, 3, 100, 6, 1000, 13, 3000, 22], value_usd: [0, 3, 10000, 6, 60000, 12, 200000, 22] },
  portRadius: { weight_t: [0, 4, 300, 7, 2000, 13, 5000, 20], value_usd: [0, 4, 30000, 8, 120000, 14, 250000, 20] },
};

export function FreightMap({ filters, filterKey, enabled, onSelectPort, onSelectPartner }) {
  const containerRef = useRef(null);
  const mapRef = useRef(null);
  const dataRef = useRef({ ports: EMPTY, partners: EMPTY, routes: EMPTY, lanes: EMPTY, departures: EMPTY });
  const stateRef = useRef({ metric: 'value_usd', portId: filters.portId, partner: filters.partner, highlight: [] });
  const fellBackRef = useRef(false);
  const [metric, setMetric] = useState('value_usd');
  const [basemapFailed, setBasemapFailed] = useState(false);
  const [hover, setHover] = useState(null);
  const [picked, setPicked] = useState(null); // a clicked port, partner or departure point
  const [segment, setSegment] = useState(null); // a clicked sea lane segment id
  const [hoverPartner, setHoverPartner] = useState(null); // route highlighted while hovering
  const [pinnedPartner, setPinnedPartner] = useState(null); // route highlighted from a card
  const dark = usePrefersDark();
  const darkRef = useRef(dark);
  darkRef.current = dark;
  // Sea trade goes on the lanes; air and other trade on direct lines. Each part is fetched with
  // its own modes, so a partner's circle and line never double-count what the lanes show.
  const lanesOn = filters.modes.includes('maritime');
  const directModes = filters.modes.filter((m) => m !== 'maritime');
  const directOn = directModes.length > 0;
  const directFilters = { ...filters, modes: directModes };

  const opts = { trackKey: filterKey };
  const portsRes = useApi((signal) => api.mapPorts(filters, { signal }), [filterKey], { ...opts, enabled, track: 'map-ports' });
  const partnersRes = useApi((signal) => api.mapPartners(directFilters, { signal }), [filterKey], { ...opts, enabled: enabled && directOn, track: 'map-partners' });
  const routesRes = useApi((signal) => api.mapRoutes(directFilters, { signal }), [filterKey], { ...opts, enabled: enabled && directOn, track: 'map-routes' });
  const lanesRes = useApi((signal) => api.mapLanes(filters, { signal }), [filterKey], { ...opts, enabled: enabled && lanesOn, track: 'map-lanes' });
  const segmentRes = useApi((signal) => api.mapLane(segment, filters, { signal }), [filterKey, segment], {
    enabled: enabled && lanesOn && segment !== null,
  });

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

    // Basemap loading. A slow first load (cold dev server, busy laptop) used to leave the plain
    // fallback for good. Now the map waits longer, and after falling back it keeps checking whether
    // the basemap is reachable, switching to it as soon as it is. The trade data shows throughout.
    let styleReady = false;
    let timer;
    let retryTimer;
    let retries = 0;
    const waitForStyle = () => {
      styleReady = false;
      clearTimeout(timer);
      timer = setTimeout(() => !styleReady && fallBack(), BASEMAP_TIMEOUT_MS);
    };
    const tryBasemapAgain = async () => {
      if (!mapRef.current || !fellBackRef.current) return;
      const url = darkRef.current ? STYLE_DARK : STYLE_LIGHT;
      try {
        const res = await fetch(url, { cache: 'no-store' });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        if (!mapRef.current || !fellBackRef.current) return;
        fellBackRef.current = false;
        setBasemapFailed(false);
        waitForStyle();
        map.setStyle(url, { diff: false });
      } catch {
        if (++retries <= BASEMAP_RETRIES) retryTimer = setTimeout(tryBasemapAgain, BASEMAP_RETRY_MS);
      }
    };
    const fallBack = () => {
      if (fellBackRef.current) return;
      clearTimeout(timer);
      fellBackRef.current = true;
      setBasemapFailed(true);
      map.setStyle(fallbackStyle(), { diff: false });
      if (++retries <= BASEMAP_RETRIES) retryTimer = setTimeout(tryBasemapAgain, BASEMAP_RETRY_MS);
    };
    waitForStyle();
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
      const [f] = map.queryRenderedFeatures(e.point, { layers: HOVER_LAYERS });
      map.getCanvas().style.cursor = f && f.layer.id !== 'routes' ? 'pointer' : '';
      setHover(f ? { x: e.point.x, y: e.point.y, layer: f.layer.id, p: f.properties } : null);
      setHoverPartner(f?.layer.id === 'departures' ? f.properties.partner_id : null);
    });
    map.on('mouseout', () => {
      setHover(null);
      setHoverPartner(null);
    });
    map.on('click', (e) => {
      if (!map.getLayer('ports')) return;
      const [f] = map.queryRenderedFeatures(e.point, { layers: CLICK_LAYERS });
      if (f?.layer.id === 'lanes') {
        setPicked(null);
        setPinnedPartner(null);
        setSegment(f.properties.segment_id);
        return;
      }
      setSegment(null);
      setPicked(f ? { layer: f.layer.id, p: f.properties } : null);
      setPinnedPartner(f?.layer.id === 'departures' ? f.properties.partner_id : null);
    });

    return () => {
      clearTimeout(timer);
      clearTimeout(retryTimer);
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
  // A mode that is switched off is cleared from the map, not left showing its last data.
  useEffect(() => {
    const updates = {
      ports: portsRes.data,
      partners: directOn ? partnersRes.data : EMPTY,
      routes: directOn ? routesRes.data : EMPTY,
      lanes: lanesOn ? lanesRes.data : EMPTY,
      departures: lanesOn ? lanesRes.data?.departures : EMPTY,
    };
    Object.entries(updates).forEach(([name, data]) => {
      if (data) dataRef.current[name] = data;
      mapRef.current?.getSource(name)?.setData(dataRef.current[name]);
    });
  }, [portsRes.data, partnersRes.data, routesRes.data, lanesRes.data, lanesOn, directOn]);

  // ── Size metric, selection and route highlight ─────────────────────
  const highlightId = hoverPartner ?? pinnedPartner;
  const highlight = (highlightId && lanesRes.data?.partner_segments?.[highlightId]) || [];
  useEffect(() => {
    stateRef.current = { metric, portId: filters.portId, partner: filters.partner, highlight, highlightId };
    const map = mapRef.current;
    if (!map?.getLayer('ports')) return;
    map.setPaintProperty('routes', 'line-width', sizeBy(metric, STOPS.routeWidth[metric]));
    map.setPaintProperty('lanes', 'line-width', sizeBy(metric, STOPS.laneWidth[metric]));
    map.setPaintProperty('partners', 'circle-radius', sizeBy(metric, STOPS.partnerRadius[metric]));
    map.setPaintProperty('departures', 'circle-radius', sizeBy(metric, STOPS.partnerRadius[metric]));
    map.setPaintProperty('ports', 'circle-radius', sizeBy(metric, STOPS.portRadius[metric]));
    map.setFilter('selected', selectedFilter(stateRef.current));
    map.setFilter('selected-partner', selectedFilter(stateRef.current));
    map.setFilter('lanes-highlight', ['in', ['get', 'segment_id'], ['literal', highlight]]);
    map.setFilter('departure-highlight', ['==', ['get', 'partner_id'], highlightId || '']);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [metric, filters.portId, filters.partner, highlight.join(','), highlightId]);

  // Close the cards when the filters change (the segment or place may no longer be on the map).
  useEffect(() => {
    setSegment(null);
    setPinnedPartner(null);
    setPicked(null);
  }, [filterKey]);

  const fitTo = (view) => mapRef.current?.fitBounds(VIEWS[view], { padding: 20 });

  const active = [portsRes, ...(lanesOn ? [lanesRes] : []), ...(directOn ? [partnersRes, routesRes] : [])];
  const loading = active.some((r) => r.status === 'loading' || r.status === 'refreshing');
  const failed = active.find((r) => r.status === 'error');
  const nPartners = partnersRes.data?.features.length ?? 0;
  const unmapped = (directOn ? partnersRes.data?.unmapped_value_usd ?? 0 : 0) + (lanesOn ? lanesRes.data?.not_drawn?.unrouted_value_usd ?? 0 : 0);
  const topRoute = directOn ? routesRes.data?.features[0]?.properties : null;
  const lanes = lanesOn ? lanesRes.data : null;
  const busiest = lanes?.features[lanes.features.length - 1]?.properties; // sorted small to large
  const nothingDrawn =
    (!lanesOn || (lanes && lanes.features.length === 0)) && (!directOn || (routesRes.data && routesRes.data.features.length === 0));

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
          {lanes &&
            `Sea trade of ${formatInt(lanes.departures.features.length)} partners is drawn along modeled sea lanes.` +
              (busiest ? ` The busiest lane segment carries ${formatUSD(busiest.value_usd)} from ${formatInt(busiest.partners)} partners.` : '')}
          {directOn &&
            routesRes.data &&
            ` ${directNoun(directModes)} trade with ${nPartners} partners is drawn as direct lines.` +
              (topRoute ? ` Largest: ${topRoute.partner_name} and ${topRoute.port_name}, ${formatUSD(topRoute.value_usd)}.` : '')}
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
            <button type="button" className="btn btn--secondary" onClick={() => active.forEach((r) => r.retry())}>
              Try again
            </button>
          </div>
        )}
        {nothingDrawn && !loading && !failed && (
          <div className="map-overlay">
            <p>No trade matches these filters.</p>
          </div>
        )}

        {hover && (
          <Tooltip x={hover.x} y={hover.y} containerWidth={containerRef.current?.clientWidth}>
            <HoverText hover={hover} />
          </Tooltip>
        )}

        {segment !== null && (
          <LaneCard
            res={segmentRes}
            highlighted={pinnedPartner}
            onHighlight={setPinnedPartner}
            onFilterPartner={onSelectPartner}
            onClose={() => {
              setSegment(null);
              setPinnedPartner(null);
            }}
          />
        )}

        {picked && (
          <PlaceCard
            picked={picked}
            directModes={directModes}
            lanesOn={lanesOn}
            selected={picked.layer === 'ports' ? filters.portId === picked.p.id : filters.partner === (picked.p.partner_id ?? picked.p.id)}
            onClose={() => {
              setPicked(null);
              setPinnedPartner(null);
            }}
            onFilter={(on) =>
              picked.layer === 'ports' ? onSelectPort(on ? picked.p.id : '') : onSelectPartner(on ? (picked.p.partner_id ?? picked.p.id) : '')
            }
          />
        )}

        <div className="map-legend" aria-hidden="true">
          {filters.modes.map((m) => (
            <span key={m}>
              <span className="swatch swatch--line" style={{ background: `var(--mode-${m})` }} />
              {m === 'maritime' ? 'Maritime (sea lanes, modeled)' : MODE_META[m].label}
            </span>
          ))}
          <span>
            <span className="legend-dot legend-dot--port" /> Puerto Rico
          </span>
          {lanesOn && (
            <span>
              <span className="legend-dot legend-dot--country legend-dot--departure" /> Departure port (sea)
            </span>
          )}
          {directOn && (
            <span>
              <span className="legend-dot legend-dot--country" /> Partner ({directNoun(directModes).toLowerCase()})
            </span>
          )}
          <span className="map-legend__note">Size shows {metric === 'value_usd' ? 'value' : 'weight'}</span>
        </div>
      </div>
      <p className="map-note">
        {lanesOn && (
          <>
            <strong>Sea lanes are modeled, not tracked.</strong> The data says which partner and which Puerto Rico port, not the route. Each
            partner's sea trade is drawn along the shortest sea route from its main port to the Puerto Rico port it used, on a shared
            network of shipping lanes, so routes going the same way merge. Real ships may take other routes or transfer cargo at regional
            hubs. Click a lane to see which partners it carries.{' '}
          </>
        )}
        {directOn &&
          `${directNoun(directModes)} trade is drawn as straight lines from a partner's center point (or a U.S. customs district's main city) to a Puerto Rico port: who trades with whom, not the route taken. `}
        U.S. mainland trade is drawn to {lanesOn && directOn ? 'San Juan (sea lanes) and the middle of the island (direct lines)' : lanesOn ? 'San Juan' : 'the middle of the island'} because
        the source doesn't say which port it used.
        {unmapped > 0 && ` ${formatUSD(unmapped)} of U.S. mainland trade (low-value and mail shipments) has no mainland location and isn't drawn.`}
        {lanesOn && ' Lane network: searoute-py (Apache-2.0), based on Oak Ridge National Laboratory\'s Global Shipping Lane Network.'}
      </p>
    </section>
  );
}

function HoverText({ hover }) {
  const p = hover.p;
  if (hover.layer === 'routes') {
    return (
      <>
        <strong>
          {p.partner_name} and {p.port_name}
        </strong>
        <div>{MODE_META[p.mode]?.long}</div>
        <div>
          {formatUSD(p.value_usd)}
          {p.mode !== 'other' && `, ${formatTonnes(p.weight_t)}`}
        </div>
      </>
    );
  }
  if (hover.layer === 'lanes') {
    return (
      <>
        <strong>Sea lane (modeled)</strong>
        <div>
          {formatInt(p.partners)} partner{p.partners === 1 ? '' : 's'}
        </div>
        <div>
          {formatUSD(p.value_usd)}, {formatTonnes(p.weight_t)}
        </div>
        <div className="tooltip__hint">Click for the list</div>
      </>
    );
  }
  if (hover.layer === 'departures') {
    return (
      <>
        <strong>{p.name}</strong>
        <div>
          Modeled departure: {p.departure_port}
          {p.via_other_country === true || p.via_other_country === 'true' ? ' (another country)' : ''}
        </div>
        <div>
          {formatUSD(p.value_usd)}, {formatTonnes(p.weight_t)}
        </div>
      </>
    );
  }
  return (
    <>
      <strong>{p.name}</strong>
      <div>{hover.layer === 'ports' ? PORT_KIND_LABELS[p.port_kind] : PARTNER_TYPE_LABELS[p.partner_type]}</div>
      <div>
        {formatUSD(p.value_usd)}, {formatTonnes(p.weight_t)}
      </div>
    </>
  );
}

/** The partners whose modeled route passes through one clicked sea lane segment. */
export function LaneCard({ res, highlighted, onHighlight, onFilterPartner, onClose }) {
  const d = res.data;
  const busy = res.status === 'loading' || res.status === 'refreshing';
  return (
    <div className="node-card lane-card" role="dialog" aria-label="Sea lane segment">
      <button type="button" className="node-card__close" aria-label="Close" onClick={onClose}>
        ×
      </button>
      <h3>Sea lane segment</h3>
      {res.status === 'error' ? (
        <>
          <p className="node-card__sub">Couldn't load this segment. {res.error?.userMessage}</p>
          <button type="button" className="btn btn--secondary btn--small" onClick={res.retry}>
            Try again
          </button>
        </>
      ) : !d ? (
        <p className="node-card__sub">Loading partners…</p>
      ) : (
        <>
          <p className="node-card__sub">
            Modeled route shared by {formatInt(d.partners.length)} partner{d.partners.length === 1 ? '' : 's'}
            {busy ? ' (updating)' : ''}
          </p>
          <dl className="node-card__stats">
            <div>
              <dt>Value</dt>
              <dd>{formatUSD(d.totals.value_usd)}</dd>
            </div>
            <div>
              <dt>Weight</dt>
              <dd>{formatTonnes(d.totals.weight_t)}</dd>
            </div>
          </dl>
          <ol className="lane-list" aria-label="Partners on this segment, by value">
            {d.partners.map((p) => (
              <li key={p.partner_id}>
                <button
                  type="button"
                  className={p.partner_id === highlighted ? 'lane-row is-on' : 'lane-row'}
                  aria-pressed={p.partner_id === highlighted}
                  onClick={() => onHighlight(p.partner_id === highlighted ? null : p.partner_id)}
                  title="Highlight this partner's whole route"
                >
                  <span className="lane-row__name">{p.name}</span>
                  <span className="lane-row__value">{formatUSD(p.value_usd)}</span>
                  <span className="lane-row__bar" aria-hidden="true">
                    <span style={{ width: `${Math.max(p.share_pct ?? 0, 1)}%` }} />
                  </span>
                  <span className="lane-row__sub">
                    {p.share_pct ?? 0}% · from {p.departure_port}
                    {p.via_other_country ? ' (another country)' : ''}
                  </span>
                </button>
              </li>
            ))}
          </ol>
          {highlighted && (
            <button type="button" className="btn btn--primary btn--small" onClick={() => onFilterPartner(highlighted)}>
              Filter to {d.partners.find((p) => p.partner_id === highlighted)?.name ?? 'this partner'}
            </button>
          )}
        </>
      )}
    </div>
  );
}

function PlaceCard({ picked, directModes = [], lanesOn = false, selected, onClose, onFilter }) {
  const p = picked.p;
  const isPort = picked.layer === 'ports';
  const isDeparture = picked.layer === 'departures';
  return (
    <div className="node-card" role="dialog" aria-label={p.name}>
      <button type="button" className="node-card__close" aria-label="Close" onClick={onClose}>
        ×
      </button>
      <h3>{p.name}</h3>
      <p className="node-card__sub">
        {isPort
          ? p.port_kind === 'island'
            ? 'U.S. mainland trade, Puerto Rico port not reported'
            : `${PORT_KIND_LABELS[p.port_kind]}, Puerto Rico`
          : PARTNER_TYPE_LABELS[p.partner_type]}
      </p>
      {isDeparture ? (
        <dl className="node-card__stats">
          <div>
            <dt>Imports</dt>
            <dd>{formatUSD(p.import_value_usd)}</dd>
          </div>
          <div>
            <dt>Exports</dt>
            <dd>{formatUSD(p.export_value_usd)}</dd>
          </div>
          <div>
            <dt>Weight</dt>
            <dd>{formatTonnes(p.weight_t)}</dd>
          </div>
        </dl>
      ) : (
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
      )}
      <p className="node-card__sub">
        {isDeparture
          ? `Sea trade only. Modeled departure port: ${p.departure_port}${p.via_other_country === true || p.via_other_country === 'true' ? ' (in another country)' : ''}. Its route is highlighted.`
          : isPort
            ? `${formatInt(p.partners)} partners. Modes: ${parseList(p.modes).map((m) => MODE_META[m]?.label).join(', ')}`
            : `${directNoun(directModes)} trade only${lanesOn ? '; sea trade is on the sea lanes' : ''}. ` +
              (p.partner_type === 'us_district'
                ? 'Trade with Puerto Rico as a whole (port not reported).'
                : `Through ${formatInt(p.ports)} Puerto Rico port${p.ports === 1 ? '' : 's'}.`)}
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

function addDataLayers(map, data, { metric, portId, partner, highlight = [], highlightId }) {
  if (map.getSource('routes')) return;
  const color = (m) => cssVar(`--mode-${m}`);
  Object.entries(data).forEach(([name, fc]) => map.addSource(name, { type: 'geojson', data: fc }));
  map.addLayer({
    id: 'lanes',
    type: 'line',
    source: 'lanes',
    layout: { 'line-cap': 'round', 'line-join': 'round' },
    paint: { 'line-color': color('maritime'), 'line-width': sizeBy(metric, STOPS.laneWidth[metric]), 'line-opacity': 0.8 },
  });
  map.addLayer({
    id: 'lanes-highlight',
    type: 'line',
    source: 'lanes',
    filter: ['in', ['get', 'segment_id'], ['literal', highlight]],
    layout: { 'line-cap': 'round', 'line-join': 'round' },
    paint: { 'line-color': cssVar('--accent'), 'line-width': 3.5 },
  });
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
  // Partner centers (air and other) and sea departure ports look alike except for the ring:
  // departure ports get the maritime blue, so they read as the start of a sea lane.
  ['partners', 'departures'].forEach((src) =>
    map.addLayer({
      id: src,
      type: 'circle',
      source: src,
      paint: {
        'circle-radius': sizeBy(metric, STOPS.partnerRadius[metric]),
        'circle-color': cssVar('--map-country'),
        'circle-opacity': 0.85,
        'circle-stroke-color': src === 'departures' ? color('maritime') : cssVar('--panel'),
        'circle-stroke-width': src === 'departures' ? 2 : 1.5,
      },
    }),
  );
  map.addLayer({
    id: 'departure-highlight',
    type: 'circle',
    source: 'departures',
    filter: ['==', ['get', 'partner_id'], highlightId || ''],
    paint: { 'circle-radius': 9, 'circle-color': 'rgba(0,0,0,0)', 'circle-stroke-color': cssVar('--accent'), 'circle-stroke-width': 3 },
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
