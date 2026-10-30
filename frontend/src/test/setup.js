import '@testing-library/jest-dom/vitest';
import { afterEach, vi } from 'vitest';
import { cleanup } from '@testing-library/react';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  window.history.replaceState(null, '', '/');
});

// jsdom has no WebGL, so the real map can't render in unit tests. The map component is
// exercised in the browser instead; here it is replaced with a do-nothing stand-in.
vi.mock('maplibre-gl', () => {
  class FakeMap {
    constructor() {
      this.handlers = {};
    }
    addControl() {}
    on(evt, fn) {
      this.handlers[evt] = fn;
    }
    once() {}
    remove() {}
    getSource() {
      return null;
    }
    getLayer() {
      return null;
    }
    getCanvas() {
      return { style: {} };
    }
    getBounds() {
      return { getWest: () => -67, getSouth: () => 17.9, getEast: () => -65.6, getNorth: () => 18.6 };
    }
    setStyle() {}
    fitBounds() {}
    get touchZoomRotate() {
      return { disableRotation() {} };
    }
  }
  return { Map: FakeMap, NavigationControl: class {}, setWorkerUrl() {} };
});
vi.mock('maplibre-gl/dist/maplibre-gl.css', () => ({}));
vi.mock('maplibre-gl/dist/maplibre-gl-worker.mjs?url', () => ({ default: '' }));

// jsdom lacks these browser APIs
window.matchMedia ??= () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
globalThis.ResizeObserver ??= class {
  observe() {}
  disconnect() {}
};
