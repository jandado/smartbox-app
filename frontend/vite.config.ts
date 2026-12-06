import { defineConfig } from 'vite';
import { svelte } from '@sveltejs/vite-plugin-svelte';

const BACKEND = 'http://127.0.0.1:8765';

// The build lands inside the Python package so the server ships one artifact.
// In dev, Vite proxies the API and the socket to the local server. The server
// enforces same-origin writes, so the proxy replaces Origin with its own host.

export default defineConfig({
  plugins: [svelte()],
  build: {
    outDir: '../src/smartbox_app/static',
    emptyOutDir: true,
  },
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': {
        target: BACKEND,
        ws: true,
        changeOrigin: true,
        headers: { origin: BACKEND },
      },
      '/ws': {
        target: BACKEND.replace('http://', 'ws://'),
        ws: true,
        changeOrigin: true,
        headers: { origin: BACKEND },
      },
    },
  },
});
