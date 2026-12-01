import { defineConfig, loadEnv } from 'vite';

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '');
  const backendUrl = env.BACKEND_URL || env.VITE_BACKEND_URL || 'http://127.0.0.1:8000';

  const proxy = {
    '/auth': { target: backendUrl, changeOrigin: true },
    '/login': { target: backendUrl, changeOrigin: true },
    '/subjects': { target: backendUrl, changeOrigin: true },
    '/ask': { target: backendUrl, changeOrigin: true },
    '/ingest': { target: backendUrl, changeOrigin: true },
    '/health': { target: backendUrl, changeOrigin: true },
    '/ready': { target: backendUrl, changeOrigin: true },
  };

  return {
    server: {
      host: '127.0.0.1',
      port: 5173,
      proxy,
    },
    preview: {
      host: '127.0.0.1',
      port: 4173,
      proxy,
    },
  };
});
