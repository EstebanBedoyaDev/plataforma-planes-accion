/** Calendario y cronograma (fase 6) cargan con datos; la guardia común falla si hay errores de consola. */
import { expect, planId, test } from '../fixtures.ts'
import { PLANS } from '../helpers/users.ts'

test('el calendario carga con eventos', async ({ pageAs }) => {
  const page = await pageAs('aprobador')
  await page.goto('/calendario')
  await expect(page.locator('.fc')).toBeVisible()
  await expect(page.locator('.fc-event').first()).toBeVisible()
})

test('el cronograma del plan carga con sus filas', async ({ apiAs, pageAs }) => {
  const plan = await planId(await apiAs('aprobador'), PLANS.sso)
  const page = await pageAs('aprobador')
  await page.goto(`/planes/${plan}?vista=cronograma`)
  await expect(page.locator('[data-gantt-row]').first()).toBeVisible()
  expect(await page.locator('[data-gantt-row]').count()).toBeGreaterThan(3)
})
