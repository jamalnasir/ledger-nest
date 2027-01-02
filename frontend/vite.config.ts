import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// In development the API runs on port 8000; in production nginx proxies /api.
const apiTarget = process.env.VITE_API_PROXY ?? 'http://localhost:8000'

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': { target: apiTarget, changeOrigin: true },
    },
  },
  test: {
    environment: 'jsdom',
    // Browser tests are run by Playwright, against a running stack.
    exclude: ['e2e/**', 'node_modules/**', 'dist/**'],
  },
})
