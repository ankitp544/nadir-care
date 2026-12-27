import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Dev requests to /api/* are forwarded to the FastAPI server.
// Set VITE_API_BASE to a full origin (for example the Render URL) in production builds.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ''),
        timeout: 180_000,
        proxyTimeout: 180_000,
      },
    },
  },
})
