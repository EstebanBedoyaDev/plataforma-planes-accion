import { defineConfig, devices } from '@playwright/test'

import { API_URL, apiEnv, PYTHON, WEB_URL } from './env.ts'

const CI = !!process.env.CI

/** Suite e2e: make e2e (scripts/run.sh levanta MySQL y Mailpit en infra/docker-compose.e2e.yml). En serie: los
 * escenarios comparten BD, Mailpit y el cerrojo del job de avisos; cada uno crea sus propios datos. */
export default defineConfig({
  testDir: './tests',
  fullyParallel: false,
  workers: 1,
  retries: CI ? 1 : 0,
  forbidOnly: CI,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  reporter: CI ? [['list'], ['html', { open: 'never' }], ['github']] : [['list'], ['html', { open: 'never' }]],
  use: {
    baseURL: WEB_URL,
    locale: 'es-GT',
    timezoneId: 'America/Guatemala',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    ...devices['Desktop Chrome'],
    viewport: { width: 1280, height: 900 },
  },
  projects: [{ name: 'chromium' }],
  webServer: [
    {
      // Migraciones + seed (BD vacía en cada corrida) + uvicorn en 127.0.0.1:8100
      command: 'bash scripts/start-api.sh',
      url: `${API_URL}/api/v1/health`,
      env: { ...(process.env as Record<string, string>), ...apiEnv(), PYTHON },
      reuseExistingServer: false,
      timeout: 180_000,
    },
    {
      // La web construida, como en producción; /api va por el proxy de vite preview a la API e2e
      command: 'npm --prefix ../apps/web run build && npm --prefix ../apps/web run preview',
      url: WEB_URL,
      env: { ...(process.env as Record<string, string>), API_PROXY: API_URL },
      reuseExistingServer: false,
      timeout: 240_000,
    },
  ],
})
