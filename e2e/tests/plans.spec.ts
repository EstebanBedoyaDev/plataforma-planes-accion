/** Alta de plan y acciones desde la pantalla: el aprobador crea un plan con fecha de finalización y una acción; el
 * jefe crea una acción en un plan de su departamento asignándose a sí mismo (fase 8). */
import { addDays, plantToday, unique } from '../env.ts'
import { expect, pick, planId, test } from '../fixtures.ts'
import { PLANS, USERS } from '../helpers/users.ts'

test('el aprobador crea un plan con fecha de finalización y una acción', async ({ pageAs }) => {
  const page = await pageAs('aprobador')
  const today = plantToday()
  const title = unique('Plan de prueba')
  const actionText = unique('Acción de prueba del aprobador')

  await page.goto('/planes')
  await page.getByRole('button', { name: 'Nuevo plan' }).click()
  const dialog = page.getByRole('dialog', { name: 'Nuevo plan' })
  await pick(dialog, /^Departamento/, 'CAL · Calidad')
  await dialog.getByLabel(/^Título/).fill(title)
  await dialog.getByLabel(/^Fecha de inicio/).fill(today)
  await dialog.getByLabel(/^Fecha de finalización/).fill(addDays(today, 90))
  await dialog.getByRole('button', { name: 'Crear plan' }).click()

  await expect(page).toHaveURL(/\/planes\/\d+$/)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(title)
  await page.getByRole('button', { name: 'Nueva acción' }).click()
  const form = page.getByRole('dialog', { name: 'Nueva acción' })
  await form.getByLabel(/^Acción/).fill(actionText)
  // Nadie se asigna a sí mismo (salvo el jefe): el aprobador no aparece entre los responsables posibles
  await form.getByLabel(/^Responsable/).click()
  await expect(page.getByRole('option', { name: USERS.aprobador.nombre, exact: true })).toHaveCount(0)
  await page.keyboard.press('Escape')
  await pick(form, /^Responsable/, USERS.responsableCal.nombre)
  await form.getByLabel(/^Fecha límite/).fill(addDays(today, 30))
  await form.getByRole('button', { name: 'Crear acción' }).click()
  await expect(form).toBeHidden()
  await expect(page.getByRole('button', { name: actionText })).toBeVisible()
})

test('el jefe crea una acción en su departamento asignándose a sí mismo', async ({ pageAs, apiAs }) => {
  const plan = await planId(await apiAs('jefeInf'), PLANS.inf)
  const page = await pageAs('jefeInf')
  const actionText = unique('Acción propia del jefe')

  await page.goto(`/planes/${plan}`)
  await page.getByRole('button', { name: 'Nueva acción' }).click()
  const form = page.getByRole('dialog', { name: 'Nueva acción' })
  await form.getByLabel(/^Acción/).fill(actionText)
  await pick(form, /^Responsable/, USERS.jefeInf.nombre)
  await form.getByLabel(/^Fecha límite/).fill(addDays(plantToday(), 20))
  await form.getByRole('button', { name: 'Crear acción' }).click()
  await expect(form).toBeHidden()

  const row = page.getByRole('row').filter({ hasText: actionText })
  await expect(row).toContainText(USERS.jefeInf.nombre)

  // Solo al crear: después el jefe no edita ni reasigna la acción (editar es del aprobador)
  await row.getByRole('button', { name: actionText }).click()
  const detail = page.getByRole('dialog', { name: /^Acción n\.º/ })
  await expect(detail).toContainText(actionText)
  await expect(detail.getByRole('button', { name: 'Editar' })).toHaveCount(0)
})

test('Gestión de actividades: tarjetas enteras clicables con cumplimiento y días que faltan', async ({ pageAs }) => {
  const page = await pageAs('aprobador')
  await page.goto('/planes')
  await expect(page.getByRole('heading', { level: 1, name: 'Gestión de actividades' })).toBeVisible()
  const card = page.getByRole('link', { name: `${PLANS.sso} (Seguridad y Salud Ocupacional)` })
  await expect(card).toContainText('Cumplimiento a la fecha')
  await expect(card).toContainText(/\d+ %|—/)
  await expect(card).not.toContainText(/exigibles/i)
  await expect(card).toContainText('Atrasadas')
  await expect(card).toContainText(/Faltan \d+ días|Falta 1 día|Finaliza hoy|Finalizó hace/)
  await card.click()
  await expect(page).toHaveURL(/\/planes\/\d+$/)
  await expect(page.getByRole('link', { name: '← Gestión de actividades' })).toBeVisible()
})
