/// <reference types="vitest" />
import { fileURLToPath, URL } from 'node:url';

import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

/**
 * The API is proxied in development so the browser sees one origin: cookies
 * work as in production and the event stream needs no CORS.
 *
 * Loopback is the default bind; `HOST` widens it on request.
 */
const host = process.env.HOST || '127.0.0.1';
// The port the API was started on; the two must be moved together.
const apiPort = process.env.API_PORT || '8000';
const webPort = Number(process.env.WEB_PORT || 5173);
// Vite answers only to IP addresses and localhost unless told which host
// names to accept: a comma-separated list, for opening the dev server by name
// from another device.
const allowedHosts = (process.env.ALLOWED_HOSTS || '')
  .split(',')
  .map((name) => name.trim())
  .filter(Boolean);
export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      '@contracts': fileURLToPath(new URL('../contracts', import.meta.url)),
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: {
    host,
    port: webPort,
    strictPort: true,
    ...(allowedHosts.length > 0 ? { allowedHosts } : {}),
    proxy: {
      '/api': {
        target: `http://127.0.0.1:${apiPort}`,
        // The Host header is kept so the API can check each request's origin.
        changeOrigin: false,
        rewrite: (path) => path.replace(/^\/api/, ''),
      },
      // The address the Access keys page gives a client is this origin's `/mcp`, which the API serves at its root.
      '/mcp': { target: `http://127.0.0.1:${apiPort}`, changeOrigin: false },
    },
  },
  test: {
    globals: true,
    environment: 'jsdom',
    setupFiles: ['./vitest.setup.ts'],
    include: ['src/**/*.test.ts', 'src/**/*.test.tsx'],
    restoreMocks: true,
  },
});
