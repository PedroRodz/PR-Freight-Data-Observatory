import { useCallback, useEffect, useRef, useState } from 'react';
import { refreshTracker } from '../lib/refreshTracker.js';

/**
 * Fetch data for one panel.
 *
 *  - Each panel fetches on its own, so one failing endpoint never blanks
 *    the rest of the dashboard (proposal §5.4 graceful degradation).
 *  - Stale requests are cancelled when filters change, so a slow old response can't overwrite a new one.
 *  - Previous data stays on screen while refreshing, to avoid flicker.
 *
 * @param {(signal: AbortSignal) => Promise<any>} fetcher
 * @param {any[]} deps          re-fetch when these change
 * @param {{enabled?: boolean, track?: string, trackKey?: string}} options
 *        track/trackKey: register this request with the Objective-3 refresh timer
 */
export function useApi(fetcher, deps, { enabled = true, track, trackKey } = {}) {
  const [state, setState] = useState({ status: enabled ? 'loading' : 'idle', data: null, error: null });
  const [attempt, setAttempt] = useState(0);
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;

  useEffect(() => {
    if (!enabled) {
      setState((s) => ({ ...s, status: 'idle', error: null }));
      return undefined;
    }
    const ctrl = new AbortController();
    setState((s) => ({ ...s, status: s.data ? 'refreshing' : 'loading', error: null }));
    if (track) refreshTracker.start(track, trackKey);

    fetcherRef.current(ctrl.signal)
      .then((data) => {
        if (ctrl.signal.aborted) return;
        setState({ status: 'success', data, error: null });
        if (track) refreshTracker.done(track, trackKey);
      })
      .catch((error) => {
        if (ctrl.signal.aborted) return;
        setState((s) => ({ status: 'error', data: s.data, error }));
        if (track) refreshTracker.done(track, trackKey, true);
      });

    return () => ctrl.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, attempt, enabled]);

  const retry = useCallback(() => setAttempt((a) => a + 1), []);
  return { ...state, retry };
}
