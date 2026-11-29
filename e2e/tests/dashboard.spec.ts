/** Tableros (fase 8, 8b y rediseño 2026-11-29): «Indicadores – Áreas» sin distrito ni finca, «Indicadores –
 * Infraestructura» con ellos; tarjetas por condición Vencida · Por vencer · Cumplida; cuenta regresiva con círculos y
 * texto para el lector de pantalla; filtros en la URL. */
import { expect, planId, test } from '../fixtures.ts'
import { PLANS } from '../helpers/users.ts'

test('tablero del plan de Infraestructura: tarjetas, Área, distrito y finca', async ({ apiAs, pageAs }) => {
  const plan = await planId(await apiAs('aprobador'), PLANS.inf)
  const page = await pageAs('aprobador')
  await page.goto(`/planes/${plan}?vista=tablero`)
  await expect(page.getByRole('heading', { name: 'Por estado' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Por condición' })).toBeVisible()
  for (const filter of ['Área', 'Distrito', 'Finca']) {
    await expect(page.getByRole('combobox', { name: filter, exact: true })).toBeVisible()
  }
  await expect(page.getByRole('heading', { name: 'Avance por distrito' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Avance por finca' })).toBeVisible()
})

test('tablero del plan de RH (áreas): sin distrito ni finca', async ({ apiAs, pageAs }) => {
  const plan = await planId(await apiAs('aprobador'), PLANS.rh)
  const page = await pageAs('aprobador')
  await page.goto(`/planes/${plan}?vista=tablero`)
  await expect(page.getByRole('heading', { name: 'Por condición' })).toBeVisible()
  for (const filter of ['Distrito', 'Finca', 'Categoría']) {
    await expect(page.getByRole('combobox', { name: filter, exact: true })).toHaveCount(0)
  }
  await expect(page.getByRole('heading', { name: 'Avance por distrito' })).toHaveCount(0)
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
  await expect(page.getByRole('combobox', { name: 'Distrito', exact: true })).toHaveCount(0)
  await expect(page.getByRole('heading', { name: 'Avance por distrito' })).toHaveCount(0)
  // Por estado, como el inicio: Total = Sin empezar + En proceso + Completadas
  const states = page.getByRole('region', { name: 'Por estado' })
  const value = async (label: string) => {
    const name = await states.getByRole('button', { name: new RegExp(`^${label}: \\d+`) }).getAttribute('aria-label')
    return Number(/: (\d+)/.exec(name ?? '')?.[1])
  }
  const parts = await Promise.all(['Sin empezar', 'En proceso', 'Completadas'].map(value))
  expect(parts.reduce((a, b) => a + b, 0)).toBe(await value('Total'))
  // Cuenta regresiva: círculos ocultos al lector y «Faltan N días» como texto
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
  for (const filter of ['Distrito', 'Finca', 'Categoría']) {
    await expect(page.getByRole('combobox', { name: filter, exact: true })).toBeVisible()
  }
  await expect(page.getByRole('heading', { name: 'Avance por distrito' })).toBeVisible()
})

test('el filtro de la URL se aplica (enlace del inicio)', async ({ pageAs }) => {
  const page = await pageAs('aprobador')
  await page.goto('/indicadores/areas?estado=completada')
  await expect(page.getByText('Filtrado por:')).toBeVisible()
  await expect(page.getByText('Estado: Completada')).toBeVisible()
  await expect(page.getByRole('heading', { name: /^Acciones del grupo elegido/ })).toBeVisible()
})

test('el jefe de RH no ve el tablero de Infraestructura', async ({ pageAs }) => {
  const page = await pageAs('jefe')
  await page.goto('/indicadores/infraestructura')
  await expect(page.getByRole('heading', { name: 'Indicadores – Infraestructura' })).toHaveCount(0)
  await page.goto('/indicadores')
  await expect(page).toHaveURL(/\/indicadores\/areas$/)
})
