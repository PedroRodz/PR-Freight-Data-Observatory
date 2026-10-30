/**
 * Measures "filter change -> every core view updated" (proposal Objective 3: within 1 second).
 *
 * Each tracked request reports start/done with the filter key it belongs to. When a new key
 * appears, a new measurement starts at the moment the user changed the filter. When the last
 * tracked request for that key finishes, the elapsed time is published. The header shows it,
 * and it is a number you can quote in the UAT / testing report.
 */

let generation = null; // { key, t0, pending:Set, failed:boolean }
let lastInteraction = 0;
let last = null; // { ms, failed, at }
const listeners = new Set();

const now = () => (typeof performance !== 'undefined' ? performance.now() : Date.now());

export const refreshTracker = {
  markInteraction() {
    lastInteraction = now();
  },

  start(name, key) {
    if (!generation || generation.key !== key) {
      const t = now();
      generation = { key, t0: t - lastInteraction < 3000 ? lastInteraction : t, pending: new Set(), failed: false };
    }
    generation.pending.add(name);
  },

  done(name, key, failed = false) {
    if (!generation || generation.key !== key) return;
    generation.pending.delete(name);
    generation.failed ||= failed;
    if (generation.pending.size === 0) {
      last = { ms: Math.round(now() - generation.t0), failed: generation.failed, at: Date.now() };
      listeners.forEach((l) => l());
    }
  },

  subscribe(listener) {
    listeners.add(listener);
    return () => listeners.delete(listener);
  },

  getSnapshot() {
    return last;
  },
};
