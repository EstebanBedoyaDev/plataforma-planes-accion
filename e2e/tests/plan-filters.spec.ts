/** Buscar y filtrar acciones en el detalle del plan (decisión del cliente, 2026-12-05; reglas-negocio §10): búsqueda
 * sin tildes, por N.º, filtros sacados del plan («Sin responsable» incluido), «Casi listas», filtros en la URL y
 * plegados a 390 px. Plan propio, creado para la prueba. Capturas en e2e/capturas/{tamaño}/plan-filtros.png. */
import path from 'node:path'

import type { APIRequestContext } from '@playwright/test'

import { addDays, plantToday, SHOTS_DIR, unique } from '../env.ts'
import { createAction, expect, pick, planId, responsibleId, test } from '../fixtures.ts'
import { PLANS, USERS } from '../helpers/users.ts'

async function newPlan(api: APIRequestContext) {
  const inf = await planId(api, PLANS.inf)
  const departamento = ((await (await api.get(`/api/v1/plans/${inf}`)).json()) as { departamento_id: number })
    .departamento_id
  const today = plantToday()
  const created = await api.post('/api/v1/plans', {
    data: { departamento_id: departamento, titulo: unique('Plan para filtrar'), fecha_inicio: today, fecha_fin: addDays(today, 180) },
  })
  expect(created.status(), await created.text()).toBe(201)
  const plan = ((await created.json()) as { id: number }).id
  const resp = await responsibleId(api, plan, USERS.jefeInf.nombre)
  const ids = {
    techo: await createAction(api, plan, {
      accion: 'Reparar el techo de la Bodega de químicos',
      responsable_id: resp,
      fecha_limite: addDays(today, 30),
      finca: 'Finca Ficticia Ñandú',
    }),
    extintor: await createAction(api, plan, {
      accion: 'Comprar extintores',
      responsable_id: null, // la encuentra el Aprobador con «Sin responsable»
      fecha_limite: addDays(today, 40),
      finca: 'Finca Ficticia Ébano',
    }),
    zanja: await createAction(api, plan, {
      accion: 'Cerrar la zanja del lindero',
      responsable_id: resp,
      fecha_limite: addDays(today, 50),
      finca: 'Finca Ficticia Ébano',
    }),
  }
  const progress = await api.patch(`/api/v1/actions/${ids.zanja}/avance`, { data: { avance: 95 } })
  expect(progress.status(), await progress.text()).toBe(200)
  return { plan, ids }
}

const counter = (n: number, total = 3) => (n === total ? `${total} acciones` : `${n} de ${total} acciones`)

test('buscar, filtrar y «Casi listas» en el plan; los filtros quedan en la URL', async ({ apiAs, pageAs }) => {
  const { plan } = await newPlan(await apiAs('aprobador'))
  const page = await pageAs('aprobador')
  await page.goto(`/planes/${plan}`)
  const bar = page.getByRole('search', { name: 'Buscar y filtrar acciones' })
  await expect(bar.getByText(counter(3))).toBeVisible()
  // Filtros solo con datos: este plan no tiene distrito ni categoría
  await expect(bar.getByLabel('Distrito')).toHaveCount(0)

  await bar.getByLabel('Buscar').fill('QUIMICOS bodega')
  await expect(bar.getByText(counter(1))).toBeVisible()
  await expect(page.getByRole('row').filter({ hasText: 'Reparar el techo' })).toHaveCount(1)
  await bar.getByLabel('Buscar').fill('')

  await pick(bar, /^Finca$/, 'Finca Ficticia Ébano')
  await expect(bar.getByText(counter(2))).toBeVisible()
  await pick(bar, /^Responsable$/, 'Sin responsable')
  await expect(bar.getByText(counter(1))).toBeVisible()
  await expect(page.getByRole('row').filter({ hasText: 'Comprar extintores' })).toHaveCount(1)
  await expect(page).toHaveURL(/finca=Finca/)
  await expect(page).toHaveURL(/responsable=ninguno/)

  // Recargar conserva los filtros; también en el cronograma
  await page.reload()
  await expect(bar.getByText(counter(1))).toBeVisible()
  // El radio del SegmentedControl de Mantine está oculto: se pulsa su etiqueta, como un usuario
  const viewOption = (name: string) => page.getByRole('radiogroup').locator('label').filter({ hasText: new RegExp(`^${name}$`) })
  await viewOption('Cronograma').click()
  await expect(page.locator('[data-gantt-row]')).toHaveCount(1)
  await expect(page).toHaveURL(/vista=cronograma/)
  await viewOption('Lista').click()
  await expect(page).not.toHaveURL(/vista=/)

  await bar.getByRole('button', { name: 'Limpiar filtros' }).click()
  await expect(bar.getByText(counter(3))).toBeVisible()
  // El input del Switch de Mantine cubre la etiqueta y es el que recibe el clic
  await bar.getByRole('switch', { name: /^Casi listas/ }).click()
  await expect(bar.getByRole('switch', { name: /^Casi listas/ })).toBeChecked()
  await expect(bar.getByText(counter(1))).toBeVisible()
  await expect(page.getByRole('row').filter({ hasText: 'Cerrar la zanja' })).toHaveCount(1)
  await expect(page).toHaveURL(/casi_listas=1/)
  await page.screenshot({ path: path.join(SHOTS_DIR, 'escritorio', 'plan-filtros.png'), fullPage: true })
})

test('a 390 px los filtros se pliegan y la página no se desplaza de lado', async ({ apiAs, pageAs }) => {
  const { plan } = await newPlan(await apiAs('aprobador'))
  const page = await pageAs('aprobador', { viewport: { width: 390, height: 844 } })
  await page.goto(`/planes/${plan}`)
  const bar = page.getByRole('search', { name: 'Buscar y filtrar acciones' })
  await expect(bar.getByLabel('Buscar')).toBeVisible()
  await expect(bar.getByLabel(/^Finca$/)).toBeHidden()
  await bar.getByRole('button', { name: /^Filtros/ }).click()
  // Los filtros se despliegan con animación: mientras «Finca» se mueve, su lista se abre y se cierra sola (CI lento).
  // Se espera a que el campo quede quieto y se reintenta abrir y elegir hasta que el filtro queda aplicado.
  const finca = bar.getByLabel(/^Finca$/)
  await expect
    .poll(async () => {
      const a = await finca.boundingBox()
      await page.waitForTimeout(150)
      const b = await finca.boundingBox()
      return !!a && !!b && a.y === b.y && a.height === b.height
    })
    .toBe(true)
  const option = page.getByRole('option', { name: 'Finca Ficticia Ñandú', exact: true })
  await expect(async () => {
    if (!(await option.isVisible())) await finca.click()
    await option.click({ timeout: 2_000 })
    await expect(bar.getByRole('button', { name: 'Filtros (1)' })).toBeVisible({ timeout: 1_000 })
  }).toPass({ timeout: 20_000 })
  await expect(bar.getByRole('button', { name: 'Filtros (1)' })).toBeVisible()
  await expect(bar.getByText(counter(1))).toBeVisible()
  await page.screenshot({ path: path.join(SHOTS_DIR, '390', 'plan-filtros.png'), fullPage: true })
  const side = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(side).toBeLessThanOrEqual(0)
})
