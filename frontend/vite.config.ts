import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/health': 'http://localhost:8000',
      '/agent': 'http://localhost:8000',
      '/actions': 'http://localhost:8000',
      '/reviews': 'http://localhost:8000',
      '/audit': 'http://localhost:8000',
    },
  },
})
