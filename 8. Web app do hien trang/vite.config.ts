import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';
import { VitePWA } from 'vite-plugin-pwa';

export default defineConfig({
  base: '/',
  plugins: [
    react(),
    tailwindcss(),
    VitePWA({
      registerType: 'autoUpdate',
      includeAssets: [
        'manifest.json',
        'icons/icon.svg',
        'icons/icon-192.png',
        'icons/icon-512.png',
        'icons/apple-touch-icon.png',
        'plugins/SiteSurveyImporter.rbz',
      ],
      manifest: false, // Using public/manifest.json directly
      workbox: {
        globPatterns: ['**/*.{js,css,html,ico,png,svg,woff2,rbz,json}'],
        navigateFallbackDenylist: [/^\/manifest\.json$/, /^\/plugins\//],
        maximumFileSizeToCacheInBytes: 6 * 1024 * 1024,
      },
    }),
  ],
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (!id.includes('node_modules')) return;
          if (id.includes('jspdf')) return 'vendor-pdf';
          if (id.includes('@tarikjabiri/dxf') || id.includes('jszip')) return 'vendor-cad-zip';
          if (id.includes('dexie') || id.includes('zod') || id.includes('lucide-react')) return 'vendor-utils';
          if (id.includes('konva') && !id.includes('react-konva')) return 'vendor-konva';
        },
      },
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
  },
});
