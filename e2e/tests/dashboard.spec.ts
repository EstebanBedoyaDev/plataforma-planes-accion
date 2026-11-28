/** Tableros (fase 8 y 8b): tarjetas por estado y condición; filtro Área y avance por distrito y finca solo donde hay
 * datos (plan ficticio de Infraestructura) y no en RH; /indicadores con tarjetas y filtro Área. */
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

test('tablero del plan de RH: tarjetas, sin Área, distrito ni finca', async ({ apiAs, pageAs }) => {
  const plan = await planId(await apiAs('aprobador'), PLANS.rh)
  const page = await pageAs('aprobador')
  await page.goto(`/planes/${plan}?vista=tablero`)
  await expect(page.getByRole('heading', { name: 'Por estado' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Por condición' })).toBeVisible()
  for (const filter of ['Área', 'Distrito', 'Finca']) {
    await expect(page.getByRole('combobox', { name: filter, exact: true })).toHaveCount(0)
  }
  await expect(page.getByRole('heading', { name: 'Avance por distrito' })).toHaveCount(0)
  await expect(page.getByRole('heading', { name: 'Avance por finca' })).toHaveCount(0)
})

test('/indicadores: tarjetas por estado y condición y filtro Área', async ({ pageAs }) => {
  const page = await pageAs('aprobador')
  await page.goto('/indicadores')
  await expect(page.getByRole('heading', { name: 'Por estado' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Por condición' })).toBeVisible()
  await expect(page.getByLabel(/^Área/).first()).toBeVisible()
})
