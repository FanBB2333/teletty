import react from '@vitejs/plugin-react';
import { defineConfig, loadEnv } from 'vite';

export default defineConfig(({ mode }) => {
  const api = loadEnv(mode, '.', 'TELETTY_').TELETTY_DEV_API;
  return {
    root: 'app',
    base: './',
    plugins: [react()],
    server: { proxy: api ? { '/api': api } : undefined },
    build: { outDir: '../../src/teletty/static', emptyOutDir: true },
  };
});
