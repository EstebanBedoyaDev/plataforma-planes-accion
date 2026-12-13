/** Fila superior sin huecos (fase 11, reglas-negocio §4.1; ref. 01 del cliente): en el tablero del plan, Áreas e
 * Infraestructura la cuenta regresiva y la columna de «N.º de actividades» / «Cumplimiento a la fecha» miden lo mismo,
 * y en ningún tablero ni en el inicio hay desborde horizontal. A 1280, 1440, 1920 y 390 px, con capturas. */
import path from 'node:path'

import type { Page } from '@playwright/test'

import { SHOTS_DIR } from '../env.ts'
import { expect, planId, test } from '../fixtures.ts'
import { PLANS } from '../helpers/users.ts'

const WIDTHS = [1280, 1440, 1920, 390]

async function expectNoGap(page: Page) {
  const countdown = page.getByRole('region', { name: 'Cuenta regresiva' })
  const kpis = page.getByRole('region', { name: 'Indicadores principales' })
  await expect(countdown).toBeVisible()
  await expect(kpis).toBeVisible()
  const a = (await countdown.boundingBox())!
  const b = (await kpis.boundingBox())!
  const desktop = page.viewportSize()!.width >= 992
  if (desktop) {
    // lado a lado: mismo borde superior e inferior
    expect(Math.abs(a.y - b.y)).toBeLessThanOrEqual(2)
    expect(Math.abs(a.y + a.height - (b.y + b.height))).toBeLessThanOrEqual(2)
  } else {
    // celular: la cuenta regresiva a todo el ancho y las dos tarjetas debajo, lado a lado
    expect(b.y).toBeGreaterThanOrEqual(a.y + a.height - 1)
    const cards = kpis.locator(':scope > *')
    const [c1, c2] = [(await cards.nth(0).boundingBox())!, (await cards.nth(1).boundingBox())!]
    expect(Math.abs(c1.y - c2.y)).toBeLessThanOrEqual(1)
    expect(Math.abs(c1.height - c2.height)).toBeLessThanOrEqual(1)
  }
}

async function expectNoOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  expect(overflow).toBeLessThanOrEqual(0)
}

for (const width of WIDTHS) {
  test(`fila superior sin huecos a ${width} px`, async ({ apiAs, pageAs }) => {
    const plan = await planId(await apiAs('aprobador'), PLANS.rh)
    const page = await pageAs('aprobador', { viewport: { width, height: 1000 } })
    const views = [
      { name: 'tablero-plan', url: `/planes/${plan}?vista=tablero` },
      { name: 'indicadores-areas', url: '/indicadores/areas' },
      { name: 'indicadores-infraestructura', url: '/indicadores/infraestructura' },
    ]
    for (const v of views) {
      await page.goto(v.url)
      await expectNoGap(page)
      await expectNoOverflow(page)
      await page.screenshot({ path: path.join(SHOTS_DIR, `fila-${width}`, `${v.name}.png`) })
    }
    await page.goto('/')
    await expect(page.locator('[data-countdown-card]')).toBeVisible()
    await expectNoOverflow(page)
    await page.screenshot({ path: path.join(SHOTS_DIR, `fila-${width}`, 'inicio.png') })
  })
}

test('cuenta regresiva flip: cuatro casillas, sin animación con reduced-motion', async ({ pageAs }) => {
  const page = await pageAs('aprobador', { reducedMotion: 'reduce' })
  await page.goto('/indicadores/areas')
  const flip = page.locator('[data-countdown]')
  await expect(flip).toBeVisible()
  await expect(flip.getByText(/^(Días|Horas|Minutos|Segundos)$/)).toHaveCount(4)
  const animation = await flip
    .locator('span')
    .first()
    .evaluate((el) => getComputedStyle(el).animationName)
  expect(animation).toBe('none')
})

test('velocímetros por departamento en Áreas: banda, % y «N de M»; clic filtra', async ({ pageAs }) => {
  const page = await pageAs('aprobador')
  await page.goto('/indicadores/areas')
  const gauges = page.getByRole('list', { name: 'Avance por departamento' })
  const first = gauges.getByRole('listitem').first().getByRole('button')
  await expect(first).toHaveAttribute('data-banda', /^(rojo|amarillo|verde|sin-acciones)$/)
  await expect(first.getByText(/^\d+ de \d+$/)).toBeVisible()
  await first.click()
  await expect(page).toHaveURL(/areas=\d+/)
})
