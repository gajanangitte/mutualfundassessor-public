import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { VitePWA } from 'vite-plugin-pwa'

// https://vite.dev/config/
export default defineConfig({
  plugins: [
    react(),
    tailwindcss(),
    VitePWA({
      registerType: 'autoUpdate',
      includeAssets: [
        'favicon-32.png',
        'apple-touch-icon.png',
        'lotus.svg',
      ],
      manifest: {
        id: '/',
        name: 'Mutual Fund Assessor',
        short_name: 'MF Assessor',
        description: 'AI-powered mutual fund analysis and portfolio assessment for Indian investors',
        theme_color: '#6366f1',
        background_color: '#0f172a',
        display: 'standalone',
        display_override: ['standalone', 'minimal-ui'],
        scope: '/',
        start_url: '/',
        orientation: 'any',
        lang: 'en-IN',
        dir: 'ltr',
        categories: ['finance', 'utilities'],
        prefer_related_applications: false,
        icons: [
          {
            src: '/pwa-192.png',
            sizes: '192x192',
            type: 'image/png',
            purpose: 'any',
          },
          {
            src: '/pwa-512.png',
            sizes: '512x512',
            type: 'image/png',
            purpose: 'any',
          },
          {
            src: '/pwa-512.png',
            sizes: '512x512',
            type: 'image/png',
            purpose: 'maskable',
          },
        ],
        shortcuts: [
          {
            name: 'My Portfolio',
            short_name: 'Portfolio',
            description: 'View and manage your mutual fund portfolio',
            url: '/portfolio',
          },
          {
            name: 'Find & Compare',
            short_name: 'Find Funds',
            description: 'Search and compare Indian mutual funds',
            url: '/explorer',
          },
          {
            name: 'Health Check',
            short_name: 'Health Check',
            description: 'Analyze portfolio risk, returns, and diversification',
            url: '/analysis',
          },
          {
            name: 'AI Insights',
            short_name: 'AI Insights',
            description: 'Open personalized portfolio insights',
            url: '/suggestions',
          },
        ],
      },
      workbox: {
        runtimeCaching: [
          {
            urlPattern: /\.(?:png|jpg|jpeg|svg|gif|webp)$/,
            handler: 'CacheFirst',
            options: {
              cacheName: 'image-cache',
              expiration: {
                maxEntries: 60,
                maxAgeSeconds: 30 * 24 * 60 * 60,
              },
            },
          },
        ],
        navigateFallbackDenylist: [/^\/api\//],
        skipWaiting: true,
        clientsClaim: true,
        cleanupOutdatedCaches: true,
      },
    }),
  ],
  build: {
    sourcemap: false,
    rollupOptions: {
      output: {
        manualChunks: {
          'vendor-react': ['react', 'react-dom', 'react-router-dom'],
          'vendor-firebase': ['firebase/app', 'firebase/auth'],
          'vendor-charts': ['recharts'],
          'vendor-motion': ['framer-motion'],
        },
      },
    },
  },
  server: {
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        configure: (proxy) => {
          proxy.on('proxyRes', (proxyRes, req) => {
            if (req.url?.includes('-stream')) {
              proxyRes.headers['cache-control'] = 'no-cache'
              proxyRes.headers['x-accel-buffering'] = 'no'
            }
          })
        },
      },
    },
    fs: { strict: true },
  },
  resolve: { preserveSymlinks: true },
})
