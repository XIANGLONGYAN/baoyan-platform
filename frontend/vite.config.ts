import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { localReaderPackage } from './scripts/local-reader-package.ts';

export default defineConfig({
  plugins: [react(), localReaderPackage()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: {
      '/web-api': { target: 'http://127.0.0.1:18080', changeOrigin: true },
    },
  },
});
