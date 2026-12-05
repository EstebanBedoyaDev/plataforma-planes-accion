/** Capturas de página completa de las pantallas principales (escritorio y 390 px) en e2e/capturas/, que CI sube
 * como artefacto; a 390 px, inicio, plan, tablero e indicadores no se desplazan de lado. */
import path from 'node:path'

import type { Page } from '@playwright/test'

import { SHOTS_DIR } from '../env.ts'
import { expect, planId, test } from '../fixtures.ts'
import { PLANS, type Role } from '../helpers/users.ts'

const VIEWPORTS = [
  { name: 'escritorio', width: 1280, height: 900 },
  { name: '390', width: 390, height: 844 },
] as const

interface Screen {
  name: string
  path: (inf: number) => string
  ready: (page: Page) => Promise<void>
  noSideScroll?: boolean
}

const heading = (page: Page) => expect(page.getByRole('heading', { level: 1 })).toBeVisible()
const SCREENS: Screen[] = [
  {
    name: 'inicio',
    path: () => '/',
    ready: (page) => expect(page.getByRole('heading', { name: 'Accesos rápidos' })).toBeVisible(),
    noSideScroll: true,
  },
  {
    name: 'gestion-de-actividades',
    path: () => '/planes',
    ready: (page) => expect(page.getByRole('heading', { level: 1, name: 'Gestión de actividades' })).toBeVisible(),
    noSideScroll: true,
  },
  {
    name: 'plan',
    path: (inf) => `/planes/${inf}`,
    ready: (page) => expect(page.getByText(/Mejora ficticia/).filter({ visible: true }).first()).toBeVisible(),
    noSideScroll: true,
  },
  {
    name: 'cronograma',
    path: (inf) => `/planes/${inf}?vista=cronograma`,
    ready: (page) => expect(page.locator('[data-gantt-row]').first()).toBeVisible(),
  },
  {
    name: 'tablero',
    path: (inf) => `/planes/${inf}?vista=tablero`,
    ready: (page) => expect(page.getByRole('heading', { name: 'Por condición' })).toBeVisible(),
    noSideScroll: true,
  },
  {
    name: 'indicadores-areas',
    path: () => '/indicadores/areas',
    ready: (page) => expect(page.getByRole('heading', { name: 'Por condición' })).toBeVisible(),
    noSideScroll: true,
  },
  {
    name: 'indicadores-infraestructura',
    path: () => '/indicadores/infraestructura',
    ready: (page) => expect(page.getByRole('heading', { name: 'Avance por distrito' })).toBeVisible(),
    noSideScroll: true,
  },
  { name: 'calendario', path: () => '/calendario', ready: (page) => expect(page.locator('.fc')).toBeVisible() },
  { name: 'importar', path: () => '/importar', ready: heading },
]

async function sideScroll(page: Page): Promise<number> {
  return page.evaluate(() => {
    const doc = document.documentElement
    return Math.max(doc.scrollWidth - doc.clientWidth, document.body.scrollWidth - document.body.clientWidth)
  })
}

for (const vp of VIEWPORTS) {
  test(`pantallas principales a ${vp.name}`, async ({ apiAs, pageAs, page: anon }) => {
    const inf = await planId(await apiAs('aprobador'), PLANS.inf)

    await anon.setViewportSize(vp)
    await anon.goto('/login')
    await expect(anon.getByRole('button', { name: 'Ingresar' })).toBeVisible()
    await anon.screenshot({ path: path.join(SHOTS_DIR, vp.name, 'login.png'), fullPage: true })

    const page = await pageAs('aprobador', { viewport: vp })
    for (const screen of SCREENS) {
      await test.step(screen.name, async () => {
        await page.goto(screen.path(inf))
        await screen.ready(page)
        await page.waitForLoadState('networkidle')
        await page.screenshot({ path: path.join(SHOTS_DIR, vp.name, `${screen.name}.png`), fullPage: true })
        if (vp.width === 390 && screen.noSideScroll) {
          expect(await sideScroll(page), `${screen.name} se desplaza de lado a 390 px`).toBeLessThanOrEqual(0)
        }
      })
    }
  })
}

/** Capturas por rol (ajustes del cliente, 2026-11-29): inicio, Gestión de actividades, los tableros que cada uno ve
 * (según `permisos.ver_tablero_*` de /auth/me) y el tablero de un plan de su alcance; a 390 px sin desplazamiento
 * lateral. Carpeta `por-rol/` dentro de cada tamaño. */
const BY_ROLE: { role: Role; plan: keyof typeof PLANS }[] = [
  { role: 'aprobador', plan: 'inf' },
  { role: 'gerencia', plan: 'inf' },
  { role: 'jefe', plan: 'rh' },
  { role: 'jefeInf', plan: 'inf' },
  { role: 'responsableSso', plan: 'sso' },
  { role: 'admin', plan: 'inf' }, // acceso total: mismo inicio que el Aprobador (2026-12-05)
]

for (const vp of VIEWPORTS) {
  test(`capturas por rol a ${vp.name}`, async ({ apiAs, pageAs }) => {
    test.setTimeout(180_000)
    for (const { role, plan } of BY_ROLE) {
      const api = await apiAs(role)
      const me = (await (await api.get('/api/v1/auth/me')).json()) as { permisos: Record<string, boolean> }
      const id = await planId(api, PLANS[plan])
      const screens: Screen[] = [
        SCREENS[0],
        SCREENS[1],
        { ...SCREENS[4], path: () => `/planes/${id}?vista=tablero` },
        ...(me.permisos.ver_tablero_areas ? [SCREENS[5]] : []),
        ...(me.permisos.ver_tablero_infraestructura ? [SCREENS[6]] : []),
      ]
      const page = await pageAs(role, { viewport: vp })
      for (const screen of screens) {
        await test.step(`${role}: ${screen.name}`, async () => {
          await page.goto(screen.path(id))
          await screen.ready(page)
          await page.waitForLoadState('networkidle')
          await page.screenshot({
            path: path.join(SHOTS_DIR, vp.name, 'por-rol', `${screen.name}-${role}.png`),
            fullPage: true,
          })
          if (vp.width === 390 && screen.noSideScroll) {
            expect(await sideScroll(page), `${screen.name} (${role}) se desplaza de lado a 390 px`).toBeLessThanOrEqual(0)
          }
        })
      }
    }
  })
}
