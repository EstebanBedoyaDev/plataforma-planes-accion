/** Cumplimiento marcado por el aprobador, sin evidencias (decisión del cliente, 2026-11-28; reglas-negocio §2.2):
 * el responsable avanza hasta 99 % y no ve evidencias; el aprobador marca la acción como cumplida con fecha y nota
 * «Cómo se verificó» y la reabre con comentario. La UI solo oculta: las reglas se comprueban también contra la API.
 * Capturas en e2e/capturas/ (escritorio y 390 px). */
import path from 'node:path'

import type { APIRequestContext, Page } from '@playwright/test'

import { addDays, EVIDENCES, plantToday, SHOTS_DIR, unique } from '../env.ts'
import { createAction, expect, planId, responsibleId, test } from '../fixtures.ts'
import { fakePdf } from '../helpers/pdf.ts'
import { PLANS, USERS } from '../helpers/users.ts'

test.skip(EVIDENCES, 'Con las evidencias encendidas rige el flujo anterior (evidence-flow.spec.ts)')

const detailOf = (page: Page) => page.getByRole('dialog', { name: /^Acción n\.º/ })
const NOTE = 'Confirmado por correo del jefe del departamento (prueba)'

async function newAction(api: APIRequestContext) {
  const plan = await planId(api, PLANS.sso)
  const id = await createAction(api, plan, {
    accion: unique('Acción cumplida por correo'),
    responsable_id: await responsibleId(api, plan, USERS.responsableSso.nombre),
    fecha_limite: addDays(plantToday(), 20),
  })
  return { plan, id, url: `/planes/${plan}?accion=${id}` }
}

test('el responsable avanza hasta 99 % y no ve evidencias ni «Marcar cumplida»', async ({ apiAs, pageAs }) => {
  const { id, url } = await newAction(await apiAs('aprobador'))
  const api = await apiAs('responsableSso')
  const page = await pageAs('responsableSso')
  await page.goto(url)
  const detail = detailOf(page)
  await expect(detail).toBeVisible()
  await expect(detail.getByRole('button', { name: 'Marcar cumplida' })).toHaveCount(0)
  await expect(detail.getByRole('button', { name: 'Enviar a revisión' })).toHaveCount(0)
  await expect(detail.getByText('Evidencias', { exact: true })).toHaveCount(0)
  await expect(detail.getByText(/Hasta 99 %/)).toBeVisible()

  await detail.getByLabel(/^Avance de la acción/).fill('99')
  await detail.getByRole('button', { name: 'Guardar' }).click()
  await expect(detail.getByLabel(/^Avance de la acción/)).toHaveValue('99 %')

  const api100 = await api.patch(`/api/v1/actions/${id}/avance`, { data: { avance: 100 } })
  expect(api100.status()).toBe(422)
  const done = await api.post(`/api/v1/actions/${id}/transicion`, { data: { destino: 'completada' } })
  expect(done.status()).toBe(403)
  const upload = await api.post(`/api/v1/actions/${id}/evidencias`, {
    multipart: { archivo: { name: 'evidencia.pdf', mimeType: 'application/pdf', buffer: fakePdf('Evidencia ficticia') } },
  })
  expect(upload.status()).toBe(409) // evidencias apagadas
})

for (const viewport of [
  { name: 'escritorio', width: 1280, height: 900 },
  { name: '390', width: 390, height: 844 },
] as const) {
  test(`el aprobador marca cumplida con fecha y nota, y la reabre con comentario (${viewport.name})`, async ({
    apiAs,
    pageAs,
  }) => {
    const { url } = await newAction(await apiAs('aprobador'))
    const page = await pageAs('aprobador', { viewport })
    await page.goto(url)
    const detail = detailOf(page)
    await detail.getByRole('button', { name: 'Marcar cumplida', exact: true }).click()
    const dialog = page.getByRole('dialog', { name: 'Marcar cumplida' })
    await expect(dialog.getByText(/No escribas datos personales/)).toBeVisible()
    await dialog.getByLabel('Fecha de cumplimiento').fill(addDays(plantToday(), -1))
    await dialog.getByLabel(/^Cómo se verificó/).fill(NOTE)
    await page.screenshot({ path: path.join(SHOTS_DIR, `marcar-cumplida-${viewport.name}.png`), fullPage: true })
    await dialog.getByRole('button', { name: 'Marcar cumplida', exact: true }).click()
    await expect(dialog).toBeHidden()

    await expect(detail).toContainText('Completada')
    await expect(detail).toContainText('Cumplida')
    await expect(detail).toContainText(NOTE)
    await expect(detail.getByText('100 %')).toBeVisible()
    await page.screenshot({ path: path.join(SHOTS_DIR, `accion-cumplida-${viewport.name}.png`), fullPage: true })

    // Reabrir: solo con comentario
    await detail.getByRole('button', { name: 'Reabrir', exact: true }).click()
    const reopen = page.getByRole('dialog', { name: 'Reabrir', exact: true })
    await expect(reopen.getByRole('button', { name: 'Reabrir', exact: true })).toBeDisabled()
    await reopen.getByLabel(/^Comentario/).fill('El hallazgo volvió a aparecer (comentario de prueba)')
    await reopen.getByRole('button', { name: 'Reabrir', exact: true }).click()
    await expect(reopen).toBeHidden()
    await expect(detail).toContainText('En proceso')
    await expect(detail).not.toContainText(NOTE)
  })
}

test('una fecha de cumplimiento futura se rechaza y gerencia ve la nota', async ({ apiAs }) => {
  const api = await apiAs('aprobador')
  const { plan, id } = await newAction(api)
  const future = await api.post(`/api/v1/actions/${id}/transicion`, {
    data: { destino: 'completada', fecha_cumplimiento: addDays(plantToday(), 1) },
  })
  expect(future.status()).toBe(422)
  const ok = await api.post(`/api/v1/actions/${id}/transicion`, { data: { destino: 'completada', nota: NOTE } })
  expect(ok.status(), await ok.text()).toBe(200)
  // Gerencia ve la nota (como las evidencias); quién la ve se prueba en detalle en test_completion_api.py
  const gerencia = await (await apiAs('gerencia')).get(`/api/v1/plans/${plan}`)
  const action = ((await gerencia.json()) as { acciones: { id: number; nota_cumplimiento: string | null }[] }).acciones
  expect(action.find((a) => a.id === id)?.nota_cumplimiento).toBe(NOTE)
})

for (const viewport of [
  { name: 'escritorio', width: 1280, height: 900 },
  { name: '390', width: 390, height: 844 },
] as const) {
  test(`fila de la lista: solo la acción principal; las demás en el menú «⋯» (${viewport.name})`, async ({
    apiAs,
    pageAs,
  }) => {
    const api = await apiAs('aprobador')
    const plan = await planId(api, PLANS.sso)
    const text = unique('Acción con menú de fila')
    const id = await createAction(api, plan, {
      accion: text,
      responsable_id: await responsibleId(api, plan, USERS.responsableSso.nombre),
      fecha_limite: addDays(plantToday(), 20),
    })
    const page = await pageAs('aprobador', { viewport })
    await page.goto(`/planes/${plan}`)
    // Escritorio: fila de la tabla; celular: tarjeta. En ambos, el bloque que contiene la acción.
    const item =
      viewport.name === 'escritorio'
        ? page.getByRole('row').filter({ hasText: text })
        : page.locator('.mantine-Card-root').filter({ hasText: text })
    await expect(item.getByRole('button', { name: 'Marcar cumplida', exact: true })).toBeVisible()
    await expect(item.getByRole('button', { name: 'Cancelar acción', exact: true })).toHaveCount(0)
    await item.getByRole('button', { name: /^Más acciones de la acción n\.º/ }).click()
    const cancel = page.getByRole('menuitem', { name: 'Cancelar acción' })
    await expect(cancel).toBeVisible()
    await expect(page.locator('.mantine-Menu-dropdown')).toHaveCSS('opacity', '1') // fin de la transición
    await page.screenshot({ path: path.join(SHOTS_DIR, `menu-fila-${viewport.name}.png`) })
    await cancel.click()
    // Misma confirmación de siempre: sin comentario no se confirma
    const confirm = page.getByRole('dialog', { name: 'Cancelar acción', exact: true })
    await expect(confirm.getByRole('button', { name: 'Cancelar acción', exact: true })).toBeDisabled()
    await confirm.getByLabel(/^Comentario/).fill('Ya no aplica (comentario de prueba)')
    await confirm.getByRole('button', { name: 'Cancelar acción', exact: true }).click()
    await expect(confirm).toBeHidden()
    const r = await api.get(`/api/v1/plans/${plan}`)
    const action = ((await r.json()) as { acciones: { id: number; estado: string }[] }).acciones.find((a) => a.id === id)
    expect(action?.estado).toBe('cancelada')
  })
}
