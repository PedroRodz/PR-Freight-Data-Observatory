import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// In development, requests to /api/* are forwarded to the backend, so the browser sees one origin
// and there are no CORS issues. Change the target (or set VITE_PROXY_TARGET) to use another backend.
export default defineConfig({
  plugins: [react()],
  // MapLibre 6 loads its web worker from a file next to itself. Vite's dependency pre-bundling
  // moves the main file into node_modules/.vite/deps without the worker, so the map breaks.
  // Excluding it keeps MapLibre in place so the worker is found.
  optimizeDeps: {
    exclude: ['maplibre-gl'],
  },
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: process.env.VITE_PROXY_TARGET || 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.js'],
    css: false,
  },
});
