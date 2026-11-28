import { defineConfig, devices } from '@playwright/test'

/** Prueba de humo de un despliegue, sin credenciales: make smoke URL=https://… (no levanta servidores). El
 * certificado se valida (sin ignoreHTTPSErrors): uno inválido hace fallar la navegación. */
export default defineConfig({
  testDir: './smoke',
  workers: 1,
  retries: 0,
  timeout: 30_000,
  reporter: [['list']],
  use: { ...devices['Desktop Chrome'], baseURL: process.env.SMOKE_URL, ignoreHTTPSErrors: false, trace: 'off' },
  projects: [{ name: 'smoke' }],
})
