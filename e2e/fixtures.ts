/**
 * Fixtures comunes de los escenarios e2e.
 *
 * - Guardia automática: cada escenario falla si alguna página tuvo errores de consola, errores de JavaScript,
 *   respuestas 5xx o peticiones caídas. Los "Failed to load resource" de respuestas 4xx esperadas (401 de /auth/me
 *   antes de entrar, login inválido) no cuentan como error de consola; las 5xx se detectan por la respuesta.
 * - `pageAs(rol)`: otra sesión (contexto aparte) con la misma guardia, para flujos entre dos personas.
 * - `apiAs(rol)`: cliente HTTP con sesión, para preparar datos que no son lo que se prueba.
 */
import {
  type APIRequestContext,
  type BrowserContext,
  expect,
  type Locator,
  type Page,
  request,
  test as base,
} from '@playwright/test'

import { seedPassword, WEB_URL } from './env.ts'
import { type Role, USERS } from './helpers/users.ts'

function watch(context: BrowserContext, problems: string[]): void {
  context.on('console', (m) => {
    if (m.type() === 'error' && !m.text().startsWith('Failed to load resource')) problems.push(`consola: ${m.text()}`)
  })
  context.on('weberror', (e) => problems.push(`error de JavaScript: ${e.error().message}`))
  context.on('response', (r) => {
    if (r.status() >= 500) problems.push(`HTTP ${r.status()}: ${r.request().method()} ${new URL(r.url()).pathname}`)
  })
  context.on('requestfailed', (r) => {
    const reason = r.failure()?.errorText ?? ''
    if (!reason.includes('ERR_ABORTED')) problems.push(`petición caída: ${new URL(r.url()).pathname} (${reason})`)
  })
}

/** Entra por el formulario de login con un correo y una contraseña, y espera el menú. */
export async function loginWith(page: Page, email: string, password: string): Promise<void> {
  await page.goto('/login')
  await page.getByLabel('Correo').fill(email)
  await page.getByLabel('Contraseña', { exact: false }).first().fill(password)
  await page.getByRole('button', { name: 'Ingresar' }).click()
  await expect(page).not.toHaveURL(/\/login/)
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
}

/** Entra con un usuario del seed. */
export async function login(page: Page, role: Role): Promise<void> {
  await loginWith(page, USERS[role].email, seedPassword())
}

export async function apiSession(role: Role): Promise<APIRequestContext> {
  const ctx = await request.newContext({ baseURL: WEB_URL })
  const r = await ctx.post('/api/v1/auth/login', { data: { email: USERS[role].email, password: seedPassword() } })
  expect(r.status(), `login por API de ${role}`).toBe(200)
  return ctx
}

interface Fixtures {
  problems: string[]
  pageAs: (
    role: Role,
    opts?: { viewport?: { width: number; height: number }; reducedMotion?: 'reduce' | 'no-preference' },
  ) => Promise<Page>
  apiAs: (role: Role) => Promise<APIRequestContext>
}

export const test = base.extend<Fixtures>({
  problems: [
    async ({}, use) => {
      const problems: string[] = []
      await use(problems)
      expect(problems, 'errores de consola, de JavaScript o respuestas 5xx en el navegador').toEqual([])
    },
    { auto: true },
  ],
  context: async ({ context, problems }, use) => {
    watch(context, problems)
    await use(context)
  },
  pageAs: async ({ browser, problems }, use) => {
    const contexts: BrowserContext[] = []
    await use(async (role, opts) => {
      const context = await browser.newContext({ viewport: opts?.viewport, reducedMotion: opts?.reducedMotion })
      contexts.push(context)
      watch(context, problems)
      const page = await context.newPage()
      await login(page, role)
      return page
    })
    for (const c of contexts) await c.close()
  },
  apiAs: async ({}, use) => {
    const sessions: APIRequestContext[] = []
    await use(async (role) => {
      const s = await apiSession(role)
      sessions.push(s)
      return s
    })
    for (const s of sessions) await s.dispose()
  },
})

export { expect }

/** Id de un plan visible por su título. */
export async function planId(api: APIRequestContext, title: string): Promise<number> {
  const r = await api.get('/api/v1/plans')
  expect(r.ok()).toBeTruthy()
  const plan = ((await r.json()) as { id: number; titulo: string }[]).find((p) => p.titulo === title)
  if (!plan) throw new Error(`No se encontró el plan «${title}»`)
  return plan.id
}

/** Id de un posible responsable del plan por su nombre. */
export async function responsibleId(api: APIRequestContext, plan: number, name: string): Promise<number> {
  const r = await api.get(`/api/v1/plans/${plan}/responsables-posibles`)
  expect(r.ok()).toBeTruthy()
  const person = ((await r.json()) as { id: number; nombre: string }[]).find((p) => p.nombre === name)
  if (!person) throw new Error(`«${name}» no puede ser responsable en el plan ${plan}`)
  return person.id
}

/** Crea una acción por la API (preparación de un escenario) y devuelve su id. */
export async function createAction(
  api: APIRequestContext,
  plan: number,
  body: {
    accion: string
    hallazgo?: string
    responsable_id: number | null
    fecha_limite: string
    finca?: string
    distrito?: string
  },
): Promise<number> {
  const r = await api.post(`/api/v1/plans/${plan}/actions`, { data: body })
  expect(r.status(), await r.text()).toBe(201)
  return ((await r.json()) as { id: number }).id
}

/** Elige una opción de un Select de Mantine (la lista se abre en un portal, fuera del diálogo). */
export async function pick(scope: Locator, label: RegExp, option: string) {
  await scope.getByLabel(label).click()
  await scope.page().getByRole('option', { name: option, exact: true }).click()
}
