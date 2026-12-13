/** Tableros (fase 8, 8b, rediseño y ajustes del cliente 2026-11-29 y 2026-12-05): «Indicadores – Áreas» solo con el
 * filtro Área y el avance por departamento (sin «completadas y sin completar»), «Indicadores – Infraestructura» con distrito, finca, categoría y prioridad; N.º de
 * actividades y cumplimiento a la fecha (sin «Avance»); tarjetas por estado sin Total y por condición Vencida · Por
 * vencer · Cumplida; cuenta regresiva flip (casillas); estado y condición, siempre visibles como chip. */
import type { Page } from '@playwright/test'

import { expect, planId, test } from '../fixtures.ts'
import { PLANS } from '../helpers/users.ts'

const combo = (page: Page, name: string) => page.getByRole('combobox', { name, exact: true })

const kpis = (page: Page) => page.getByRole('region', { name: 'Indicadores principales' })

/** Fila de KPIs: N.º de actividades y después cumplimiento, sin «Avance»; sin textos de exigibles ni de canceladas en
 * la página (las tablas «Ver como tabla» sí tienen su columna «Avance» por grupo: no es la tarjeta). */
async function expectKpis(page: Page) {
  const row = kpis(page)
  await expect(row).toBeVisible()
  const labels = await row.locator(':scope > *').evaluateAll((els) => els.map((el) => el.firstElementChild?.textContent))
  expect(labels).toEqual(['N.º de actividades', 'Cumplimiento a la fecha'])
  const main = page.getByRole('main')
  await expect(main).not.toContainText(/exigibles/i)
  // El texto de apoyo de la tarjeta Total (con mayúscula); los subtítulos «(sin canceladas)» de los gráficos siguen
  await expect(main.getByText('Sin canceladas', { exact: true })).toHaveCount(0)
  await expect(page.getByRole('combobox', { name: /^(Estado|Condición)$/ })).toHaveCount(0)
  const countdown = page.getByRole('region', { name: 'Cuenta regresiva' })
  await expect(countdown).not.toContainText(/Hasta la|Día \d+ de \d+|del tiempo/)
}

/** Valor de la tarjeta KPI «N.º de actividades». */
async function totalActivities(page: Page): Promise<number> {
  const label = kpis(page).getByText('N.º de actividades', { exact: true })
  return Number(await label.locator('xpath=following-sibling::*[1]').textContent())
}

test('tablero del plan de Infraestructura: tarjetas, Área, distrito y finca', async ({ apiAs, pageAs }) => {
  const plan = await planId(await apiAs('aprobador'), PLANS.inf)
  const page = await pageAs('aprobador')
  await page.goto(`/planes/${plan}?vista=tablero`)
  await expect(page.getByRole('heading', { name: 'Por estado' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Por condición' })).toBeVisible()
  for (const filter of ['Área', 'Distrito', 'Finca', 'Categoría', 'Prioridad']) {
    await expect(combo(page, filter)).toBeVisible()
  }
  await expectKpis(page)
  await expect(page.getByRole('heading', { name: 'Avance por prioridad' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Avance por distrito' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Avance por finca' })).toBeVisible()
})

test('tablero del plan de RH (áreas): solo el filtro Área y sin «Avance por prioridad»', async ({ apiAs, pageAs }) => {
  const plan = await planId(await apiAs('aprobador'), PLANS.rh)
  const page = await pageAs('aprobador')
  await page.goto(`/planes/${plan}?vista=tablero`)
  await expect(page.getByRole('heading', { name: 'Por condición' })).toBeVisible()
  for (const filter of ['Distrito', 'Finca', 'Categoría', 'Prioridad']) {
    await expect(combo(page, filter)).toHaveCount(0)
  }
  await expectKpis(page)
  await expect(page.getByRole('heading', { name: 'Avance por distrito' })).toHaveCount(0)
  await expect(page.getByRole('heading', { name: 'Avance por prioridad' })).toHaveCount(0)
})

test('Indicadores – Áreas: tarjetas por condición, cuenta regresiva y sin distrito ni finca', async ({ pageAs }) => {
  const page = await pageAs('aprobador')
  await page.goto('/indicadores/areas')
  await expect(page.getByRole('heading', { level: 1, name: 'Indicadores – Áreas' })).toBeVisible()
  const cards = page.getByRole('region', { name: 'Por condición' })
  for (const label of ['Vencida', 'Por vencer', 'Cumplida']) {
    await expect(cards.getByRole('button', { name: new RegExp(`^${label}:`) })).toBeVisible()
  }
  for (const label of ['Al día', 'Cumplida tarde', 'En revisión']) {
    await expect(cards.getByRole('button', { name: new RegExp(`^${label}:`) })).toHaveCount(0)
  }
  for (const filter of ['Distrito', 'Finca', 'Categoría', 'Prioridad']) await expect(combo(page, filter)).toHaveCount(0)
  await expect(page.getByRole('heading', { name: 'Avance por distrito' })).toHaveCount(0)
  await expect(page.getByRole('heading', { name: 'Avance por prioridad' })).toHaveCount(0)
  await expectKpis(page)
  // Por estado sin Total: Sin empezar + En proceso + Completadas = N.º de actividades (ningún número repetido)
  const states = page.getByRole('region', { name: 'Por estado' })
  await expect(states.getByRole('button', { name: /^Total:/ })).toHaveCount(0)
  const value = async (label: string) => {
    const name = await states.getByRole('button', { name: new RegExp(`^${label}: \\d+`) }).getAttribute('aria-label')
    return Number(/: (\d+)/.exec(name ?? '')?.[1])
  }
  const parts = await Promise.all(['Sin empezar', 'En proceso', 'Completadas'].map(value))
  expect(parts.reduce((a, b) => a + b, 0)).toBe(await totalActivities(page))
  // Avance por departamento (como distrito/finca de Infraestructura); el gráfico «completadas y sin completar» por
  // departamento lo quitó el cliente (2026-12-05)
  await expect(page.getByRole('heading', { name: 'Avance por departamento' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Por departamento: completadas y sin completar' })).toHaveCount(0)
  const bars = page.getByRole('list', { name: 'Avance por departamento' })
  await expect(bars.getByRole('listitem').first()).toBeVisible()
  // Clic en un departamento: filtro «Área» visible, que se quita
  await bars.getByRole('listitem').first().click()
  await expect(page).toHaveURL(/areas=\d+/)
  await expect(page.getByText(/^Área: /)).toBeVisible()
  await page.getByRole('button', { name: /^Quitar área / }).click()
  await expect(page).not.toHaveURL(/areas=/)
  // Cuenta regresiva: casillas ocultas al lector y «Faltan N días» como texto
  const countdown = page.locator('[data-countdown-card]')
  await expect(countdown.locator('[data-countdown]')).toBeVisible()
  await expect(countdown.locator('[data-countdown]')).toHaveAttribute('aria-hidden', 'true')
  await expect(countdown.getByText(/^(Faltan \d+ días|Falta 1 día|Finaliza hoy) ·/).first()).toBeAttached()
  await expect(countdown.locator('[aria-live]')).toHaveCount(0)
})

test('Indicadores – Infraestructura: filtros y gráficas de distrito y finca', async ({ pageAs }) => {
  const page = await pageAs('aprobador')
  await page.goto('/indicadores/infraestructura')
  await expect(page.getByRole('heading', { level: 1, name: 'Indicadores – Infraestructura' })).toBeVisible()
  for (const filter of ['Distrito', 'Finca', 'Categoría', 'Prioridad']) await expect(combo(page, filter)).toBeVisible()
  await expectKpis(page)
  await expect(page.getByRole('heading', { name: 'Avance por distrito' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Avance por departamento' })).toHaveCount(0)
})

test('el filtro de estado de la URL (enlace del inicio) se ve y se quita, aunque no haya lista Estado', async ({
  pageAs,
}) => {
  const page = await pageAs('aprobador')
  await page.goto('/indicadores/areas?estado=completada')
  await expect(page.getByText('Filtrado por:')).toBeVisible()
  await expect(page.getByText('Estado: Completada')).toBeVisible()
  await expect(page.getByRole('region', { name: 'Por estado' }).getByRole('button', { pressed: true })).toHaveCount(1)
  await expect(page.getByRole('heading', { name: /^Acciones del grupo elegido/ })).toBeVisible()
  await page.getByRole('button', { name: 'Quitar filtro Estado' }).click()
  await expect(page.getByText('Filtrado por:')).toHaveCount(0)
  await expect(page).not.toHaveURL(/estado=/)
})

test('en Áreas, un enlace con prioridad no deja un filtro oculto activo', async ({ pageAs }) => {
  const page = await pageAs('aprobador')
  await page.goto('/indicadores/areas?prioridad=alta')
  await expect(page.getByRole('heading', { name: 'Por estado' })).toBeVisible()
  await expect(page.getByText('Filtrado por:')).toHaveCount(0)
  await expect(page.getByRole('heading', { name: /^Acciones del grupo elegido/ })).toHaveCount(0)
})

test('el jefe de RH no ve el tablero de Infraestructura', async ({ pageAs }) => {
  const page = await pageAs('jefe')
  await page.goto('/indicadores/infraestructura')
  await expect(page.getByRole('heading', { name: 'Indicadores – Infraestructura' })).toHaveCount(0)
  await page.goto('/indicadores')
  await expect(page).toHaveURL(/\/indicadores\/areas$/)
})

test('evolución del cumplimiento en el tablero del plan y en Áreas, sin estado ni condición', async ({
  apiAs,
  pageAs,
}) => {
  const api = await apiAs('aprobador')
  const plan = await planId(api, PLANS.rh)
  const res = await api.get(`/api/v1/plans/${plan}/tablero/evolucion`)
  expect(res.ok()).toBeTruthy()
  const body = await res.json()
  expect(body.puntos.at(-1).fecha).toBe(body.hoy_planta) // el último punto es hoy, en vivo

  const page = await pageAs('aprobador')
  await page.goto(`/planes/${plan}?vista=tablero`)
  await expect(page.getByRole('heading', { name: 'Cumplimiento semana a semana' })).toBeVisible()
  // Sin el job en este entorno no hay fotos: el gráfico lo dice en vez de quedar vacío
  await expect(page.getByText(/^La evolución empieza hoy/)).toBeVisible()

  await page.goto('/indicadores/areas?estado=completada')
  await expect(page.getByText('El filtro de estado no se aplica a la evolución.', { exact: false })).toBeVisible()
})
