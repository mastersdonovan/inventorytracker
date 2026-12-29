import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      // 127.0.0.1, not localhost: on macOS, AirPlay answers localhost:5000.
      '/api': 'http://127.0.0.1:5000',
    },
  },
})
