import path from 'path';
import { defineConfig } from 'vite';

/** 产物输出到静态资源目录，供 index.html 引用 */
export default defineConfig({
  build: {
    lib: {
      entry: path.resolve(__dirname, 'src/main.ts'),
      name: 'MascotLive2DShim',
      formats: ['iife'],
      fileName: () => 'mascot_live2d.bundle.js',
    },
    outDir: path.resolve(__dirname, '../static/mascot/bundle'),
    emptyOutDir: true,
    sourcemap: true,
  },
});
