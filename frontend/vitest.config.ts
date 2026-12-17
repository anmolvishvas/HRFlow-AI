import { fileURLToPath } from 'node:url'

import { configDefaults, defineConfig, mergeConfig } from 'vitest/config'

import viteConfig from './vite.config.ts'

export default mergeConfig(
  viteConfig,
  defineConfig({
    test: {
      environment: 'jsdom',
      include: ['src/**/*.spec.ts'],
      exclude: [...configDefaults.exclude],
      root: fileURLToPath(new URL('./', import.meta.url)),
      // Node's fetch needs absolute URLs; jsdom serves the page at localhost:3000.
      env: { VITE_API_BASE_URL: 'http://localhost:3000/api/v1' },
    },
  }),
)
