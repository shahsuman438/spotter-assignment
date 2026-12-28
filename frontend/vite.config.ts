import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// In Docker the backend is reachable as http://backend:8000; locally as localhost.
const apiProxyTarget = process.env.VITE_PROXY_TARGET ?? 'http://localhost:8000'
// Bind-mounted files on Windows/macOS hosts don't emit fs events inside containers.
const usePolling = process.env.VITE_USE_POLLING === 'true'

export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    port: 5173,
    strictPort: true,
    watch: usePolling ? { usePolling: true, interval: 300 } : undefined,
    proxy: {
      '/api': { target: apiProxyTarget, changeOrigin: true },
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    css: false,
  },
})
