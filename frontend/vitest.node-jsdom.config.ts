// 备用 vitest 配置：与 `npm test`（jsdom 环境）跑同一套用例，但把 worker 环境换成 node，
// 由 jsdom-bootstrap.ts 在 setup 阶段手动注入 DOM 全局。
//
// 用途：当 `npm test` 在受限环境报 "Timeout waiting for worker to respond"
// （vitest 内部 START_TIMEOUT 写死 60s、无法调参）时，改用本配置即可跑通，代价是慢。
import { configDefaults, defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';
import path from 'path';

export default defineConfig({
  plugins: [react()],
  test: {
    environment: 'node',
    setupFiles: ['./jsdom-bootstrap.ts', './src/__tests__/setup.ts'],
    globals: true,
    exclude: [...configDefaults.exclude, 'e2e/**'],
  },
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
});
