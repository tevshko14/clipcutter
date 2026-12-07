import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import path from 'node:path'

const motionEngineDir = path.resolve(__dirname, '../motion_engine')

export default defineConfig({
  plugins: [react(), tailwindcss()],
  base: '/',
  resolve: {
    alias: {
      '@': path.resolve(__dirname, 'src'),
      '@motion': path.resolve(motionEngineDir, 'src'),
      '@remotion/player': path.resolve(motionEngineDir, 'node_modules/@remotion/player'),
      remotion: path.resolve(motionEngineDir, 'node_modules/remotion'),
      react: path.resolve(__dirname, 'node_modules/react'),
      'react-dom': path.resolve(__dirname, 'node_modules/react-dom'),
    },
    dedupe: ['react', 'react-dom'],
  },
  build: {
    outDir: '../ui_dist',
    emptyOutDir: true,
    assetsDir: 'ui_assets',
  },
  server: {
    port: 5173,
    fs: {
      allow: ['..'],
    },
    proxy: {
      '/api': 'http://127.0.0.1:5557',
      '/legacy': 'http://127.0.0.1:5557',
    },
  },
})
