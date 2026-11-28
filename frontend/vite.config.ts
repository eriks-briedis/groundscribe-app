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
    // Vite refuses unknown host names; allow mDNS names for LAN use.
    allowedHosts: ['.local'],
    proxy: {
      '/api': {
        target: `http://127.0.0.1:${apiPort}`,
        // The Host header is kept so the API can check each request's origin.
        changeOrigin: false,
        rewrite: (path) => path.replace(/^\/api/, ''),
      },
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
