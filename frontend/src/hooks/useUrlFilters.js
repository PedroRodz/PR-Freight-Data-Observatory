import { useCallback, useEffect, useRef, useState } from 'react';
import { DEFAULT_FILTERS, filtersFromSearch, filtersToSearch } from '../lib/filters.js';
import { refreshTracker } from '../lib/refreshTracker.js';

/**
 * Filters live in the URL query string. Returns [filters, setFilters, resetFilters].
 *
 * setFilters(patch, { replace }) — `replace: true` updates the URL without adding a history
 * entry (used for map panning, which would otherwise flood the back button).
 */
export function useUrlFilters() {
  const [filters, setState] = useState(() => filtersFromSearch(window.location.search));
  const replaceNext = useRef(false);

  // Back / forward buttons
  useEffect(() => {
    const onPop = () => setState(filtersFromSearch(window.location.search));
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, []);

  // Keep the URL in sync with state
  useEffect(() => {
    const search = filtersToSearch(filters);
    if (search === window.location.search) return;
    const url = `${window.location.pathname}${search}${window.location.hash}`;
    if (replaceNext.current) window.history.replaceState(null, '', url);
    else window.history.pushState(null, '', url);
    replaceNext.current = false;
  }, [filters]);

  const setFilters = useCallback((patch, { replace = false } = {}) => {
    replaceNext.current = replace;
    refreshTracker.markInteraction();
    setState((prev) => ({ ...prev, ...(typeof patch === 'function' ? patch(prev) : patch) }));
  }, []);

  const resetFilters = useCallback(() => {
    refreshTracker.markInteraction();
    setState({ ...DEFAULT_FILTERS });
  }, []);

  return [filters, setFilters, resetFilters];
}

/** Returns `value` after it has stopped changing for `ms` milliseconds. */
export function useDebounced(value, ms) {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}
