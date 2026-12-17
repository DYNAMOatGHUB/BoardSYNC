import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  server: {
    port: 9101,          // same port start_all.sh and nginx use
    open: false,
    allowedHosts: ['localhost', '127.0.0.1', 'frontend_dashboard', 'boardsync.local', 'all'],

    // ── Dev proxy — mirrors Nginx routing so API paths work without Nginx in dev ──
    proxy: {
      '/api/vision': {
        target: 'http://localhost:8101',
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api\/vision/, ''),
      },
      '/api/audio': {
        target: 'http://localhost:8100',
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api\/audio/, ''),
      },
      '/api/reasoning': {
        target: 'http://localhost:8102',
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api\/reasoning/, ''),
      },
    },
  },
});

