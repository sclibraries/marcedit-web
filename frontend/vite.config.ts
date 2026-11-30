import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

export default defineConfig({
  base: '/marcedit-next/',
  plugins: [react(), tailwindcss()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: {
      '/marcedit-next/api/': {
        target: 'http://127.0.0.1:8503',
      },
    },
  },
  build: {
    assetsInlineLimit: 0,
  },
  test: {
    environment: 'node',
  },
});
