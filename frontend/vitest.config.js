import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'
import { realpathSync } from 'fs'
import path from 'path'
import { fileURLToPath } from 'url'

// Resolve subst/mapped drives to real paths (needed for Vite's /@fs/ resolver on Windows)
const root = realpathSync.native(path.dirname(fileURLToPath(import.meta.url))).replace(/\\/g, '/')

export default defineConfig({
  plugins: [react()],
  server: {
    fs: { allow: [root] },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: [`${root}/src/test/setup.js`],
    css: false,
    exclude: ['e2e/**', 'node_modules/**'],
  },
})
