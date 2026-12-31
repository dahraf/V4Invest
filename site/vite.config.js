import { defineConfig } from 'vite';

// VITE_PREVIEW=1 builds the shareable preview: relative paths and in-memory routes.
export default defineConfig({
  base: process.env.VITE_PREVIEW ? './' : process.env.SITE_BASE || '/V4Invest/',
  esbuild: { jsx: 'automatic' },
  build: { outDir: 'build', emptyOutDir: true, modulePreload: { polyfill: false } },
});
