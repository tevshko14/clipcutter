import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import path from 'node:path'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  base: '/',
  resolve: {
    alias: {
      '@': path.resolve(__dirname, 'src'),
    },
  },
  build: {
    outDir: '../ui_dist',
    emptyOutDir: true,
    assetsDir: 'ui_assets',
  },
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://127.0.0.1:5557',
      '/legacy': 'http://127.0.0.1:5557',
    },
  },
})
