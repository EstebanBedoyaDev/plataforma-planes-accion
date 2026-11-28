/**
 * Humo de producción sin credenciales: HTTPS válido, cabeceras de seguridad, la página de entrada carga sin errores,
 * /api responde 401 sin sesión y el healthcheck de la API está OK. Las cabeceras las pone el proxy del despliegue.
 */
import { expect, test } from '@playwright/test'

const URL_BASE = process.env.SMOKE_URL ?? ''

test.beforeAll(() => {
  expect(URL_BASE, 'Uso: make smoke URL=https://…').toMatch(/^https:\/\/[^/]+/)
})

test('HTTPS válido y cabeceras de seguridad en la página de entrada', async ({ request }) => {
  const r = await request.get('/', { maxRedirects: 0 })
  expect(r.status()).toBe(200)
  const h = r.headers()
  const hsts = h['strict-transport-security'] ?? ''
  expect(hsts, 'Strict-Transport-Security').toMatch(/max-age=\d+/)
  expect(Number(/max-age=(\d+)/.exec(hsts)?.[1]), 'HSTS de al menos 180 días').toBeGreaterThanOrEqual(15_552_000)
  expect(h['x-content-type-options'], 'X-Content-Type-Options').toBe('nosniff')
  const csp = h['content-security-policy'] ?? ''
  const frames = /^(deny|sameorigin)$/i.test(h['x-frame-options'] ?? '') || /frame-ancestors/i.test(csp)
  expect(frames, 'X-Frame-Options (DENY/SAMEORIGIN) o CSP frame-ancestors').toBeTruthy()
  expect(h['referrer-policy'], 'Referrer-Policy').toBeTruthy()
  if (!csp) test.info().annotations.push({ type: 'aviso', description: 'Sin Content-Security-Policy' })
})

test('HTTP redirige a HTTPS', async ({ request }) => {
  const http = URL_BASE.replace(/^https:/, 'http:')
  const r = await request.get(http, { maxRedirects: 0, failOnStatusCode: false }).catch(() => null)
  test.skip(r === null, 'El puerto 80 no responde (aceptable si solo se publica HTTPS)')
  expect([301, 302, 307, 308]).toContain(r!.status())
  expect(r!.headers()['location'] ?? '').toMatch(/^https:\/\//)
})

test('la página de entrada carga sin errores de consola', async ({ page }) => {
  const errors: string[] = []
  page.on('console', (m) => {
    if (m.type() === 'error' && !m.text().startsWith('Failed to load resource')) errors.push(m.text())
  })
  page.on('pageerror', (e) => errors.push(e.message))
  const resp = await page.goto('/')
  expect(resp?.ok()).toBeTruthy()
  await expect(page.getByRole('button', { name: 'Ingresar' })).toBeVisible()
  expect(errors).toEqual([])
})

test('la API responde 401 sin sesión', async ({ request }) => {
  const r = await request.get('/api/v1/auth/me', { failOnStatusCode: false })
  expect(r.status()).toBe(401)
})

test('healthcheck de la API OK', async ({ request }) => {
  const r = await request.get('/api/v1/health')
  expect(r.status()).toBe(200)
  expect(await r.json()).toEqual({ status: 'ok' })
})
