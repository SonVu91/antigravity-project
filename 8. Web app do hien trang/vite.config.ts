import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';
import { VitePWA } from 'vite-plugin-pwa';
import { readFileSync } from 'node:fs';

const pkg = JSON.parse(readFileSync(new URL('./package.json', import.meta.url), 'utf-8'));
const APP_VERSION: string = pkg.version || '1.0.0';
const BUILD_ID = `${APP_VERSION}-${Date.now().toString(36)}`;

function emitVersionJson() {
  return {
    name: 'emit-version-json',
    generateBundle(this: { emitFile: (f: { type: 'asset'; fileName: string; source: string }) => void }) {
      this.emitFile({
        type: 'asset',
        fileName: 'version.json',
        source: JSON.stringify(
          { version: APP_VERSION, buildId: BUILD_ID, builtAt: new Date().toISOString() },
          null,
          2
        ),
      });
    },
  };
}

export default defineConfig({
  base: '/',
  define: {
    __APP_VERSION__: JSON.stringify(APP_VERSION),
    __BUILD_ID__: JSON.stringify(BUILD_ID),
  },
  plugins: [
    react(),
    tailwindcss(),
    emitVersionJson(),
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
        skipWaiting: true,
        clientsClaim: true,
        cleanupOutdatedCaches: true,
        globPatterns: ['**/*.{js,css,html,ico,png,svg,woff2,rbz}'],
        globIgnores: ['**/version.json'],
        navigateFallback: undefined,
        runtimeCaching: [
          {
            urlPattern: ({ request }) => request.mode === 'navigate',
            handler: 'NetworkFirst',
            options: {
              cacheName: 'html-nav-cache',
              networkTimeoutSeconds: 3,
              expiration: { maxEntries: 5 },
            },
          },
        ],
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
