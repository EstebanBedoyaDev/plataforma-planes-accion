/** Flujo de evidencias (reglas de dominio 2, reglas-negocio §2.4): sin evidencia no se envía a revisión; el
 * responsable sube y envía; un aprobador rechaza (solo con comentario); el responsable vuelve a enviar; el aprobador
 * aprueba → Completada, con la primera evidencia rechazada y la segunda aprobada. La UI solo oculta: las reglas se
 * comprueban también contra la API (403 / 422). */
import type { APIRequestContext, Locator, Page } from '@playwright/test'

import { addDays, EVIDENCES, plantToday, unique } from '../env.ts'
import { createAction, expect, planId, responsibleId, test } from '../fixtures.ts'
import { fakePdf } from '../helpers/pdf.ts'
import { PLANS, USERS } from '../helpers/users.ts'

// Solo con las evidencias encendidas; por defecto el aprobador marca cumplida (completion.spec.ts)
test.skip(!EVIDENCES, 'Evidencias apagadas (EVIDENCIAS_HABILITADAS=false, como en producción)')

const detailOf = (page: Page) => page.getByRole('dialog', { name: /^Acción n\.º/ })

/** Botón de transición en el detalle de la acción y su confirmación (otro diálogo con el mismo título). */
async function transition(page: Page, label: string, comment?: string) {
  await detailOf(page).getByRole('button', { name: label, exact: true }).click()
  const confirm = page.getByRole('dialog', { name: label, exact: true })
  if (comment) await confirm.getByLabel(/^Comentario/).fill(comment)
  await confirm.getByRole('button', { name: label, exact: true }).click()
  await expect(confirm).toBeHidden()
}

async function uploadPdf(page: Page, name: string) {
  const detail = detailOf(page)
  const chooser = page.waitForEvent('filechooser')
  await detail.getByRole('button', { name: 'Adjuntar evidencia' }).click()
  await (await chooser).setFiles({ name, mimeType: 'application/pdf', buffer: fakePdf(`Evidencia ficticia ${name}`) })
  await expect(detail.getByText(name)).toBeVisible()
}

/** Bloque de la evidencia `name` (sin la otra, `other`) que muestra la revisión `review`. */
function evidenceItem(scope: Locator, name: string, other: string, review: string): Locator {
  return scope.locator('div').filter({ hasText: name }).filter({ hasNotText: other }).filter({ hasText: review }).last()
}

function apiTransition(api: APIRequestContext, id: number, destino: string, comentario?: string) {
  return api.post(`/api/v1/actions/${id}/transicion`, { data: comentario ? { destino, comentario } : { destino } })
}

function apiUpload(api: APIRequestContext, id: number, name: string) {
  return api.post(`/api/v1/actions/${id}/evidencias`, {
    multipart: { archivo: { name, mimeType: 'application/pdf', buffer: fakePdf(name) } },
  })
}

test('evidencia: enviar, rechazar con comentario, reenviar y aprobar', async ({ apiAs, pageAs }) => {
  const api = await apiAs('aprobador')
  const plan = await planId(api, PLANS.sso)
  const id = await createAction(api, plan, {
    accion: unique('Acción con evidencia'),
    responsable_id: await responsibleId(api, plan, USERS.responsableSso.nombre),
    fecha_limite: addDays(plantToday(), 25),
  })
  const url = `/planes/${plan}?accion=${id}`
  const responsibleApi = await apiAs('responsableSso')

  const responsible = await pageAs('responsableSso')
  await responsible.goto(url)
  const detail = detailOf(responsible)
  await transition(responsible, 'Iniciar')
  // Completada = evidencia aprobada: sin evidencia no hay "Enviar a revisión" ni la API lo acepta
  await expect(detail.getByRole('button', { name: 'Enviar a revisión' })).toHaveCount(0)
  expect((await apiTransition(responsibleApi, id, 'en_revision')).status()).toBe(422)

  await uploadPdf(responsible, 'evidencia-uno.pdf')
  await transition(responsible, 'Enviar a revisión')
  await expect(detail).toContainText('En revisión')
  // Nadie aprueba su propia acción (y quien subió no aprueba): ni botón ni API
  await expect(detail.getByRole('button', { name: 'Aprobar' })).toHaveCount(0)
  expect((await apiTransition(responsibleApi, id, 'completada')).status()).toBe(403)

  const approver = await pageAs('aprobador')
  await approver.goto(url)
  // El rechazo exige comentario: el botón de confirmar no se habilita sin él y la API responde 422
  await detailOf(approver).getByRole('button', { name: 'Rechazar', exact: true }).click()
  const confirm = approver.getByRole('dialog', { name: 'Rechazar', exact: true })
  await expect(confirm.getByRole('button', { name: 'Rechazar', exact: true })).toBeDisabled()
  await confirm.getByRole('button', { name: 'Volver' }).click()
  expect((await apiTransition(api, id, 'en_progreso')).status()).toBe(422)
  await transition(approver, 'Rechazar', 'Falta la firma del supervisor (comentario de prueba)')
  await expect(detailOf(approver)).toContainText('En progreso')

  await responsible.reload()
  await expect(detail).toContainText('Falta la firma del supervisor')
  await uploadPdf(responsible, 'evidencia-dos.pdf')
  await transition(responsible, 'Enviar a revisión')
  await expect(detail.getByRole('button', { name: 'Aprobar' })).toHaveCount(0)

  await approver.reload()
  await transition(approver, 'Aprobar')
  const final = detailOf(approver)
  await expect(final).toContainText('Completada')
  // La primera evidencia quedó rechazada y la segunda aprobada
  await expect(evidenceItem(final, 'evidencia-uno.pdf', 'evidencia-dos.pdf', 'Rechazada')).toBeVisible()
  await expect(evidenceItem(final, 'evidencia-dos.pdf', 'evidencia-uno.pdf', 'Aprobada')).toBeVisible()
})

test('quien subió evidencia no la aprueba aunque ya no sea el responsable', async ({ apiAs, pageAs }) => {
  // reglas-negocio §2.4: no aprueba ni rechaza quien subió cualquier evidencia de la acción, en cualquier ciclo.
  // El suplente (aprobador) es responsable, sube y envía; el titular rechaza y reasigna; el suplente ya no es el
  // responsable, pero subió evidencia: no ve "Aprobar" y la API le responde 403. El titular sí aprueba.
  const titular = await apiAs('aprobador')
  const suplente = await apiAs('suplente')
  const plan = await planId(titular, PLANS.sso)
  const id = await createAction(titular, plan, {
    accion: unique('Acción del suplente'),
    responsable_id: await responsibleId(titular, plan, USERS.suplente.nombre),
    fecha_limite: addDays(plantToday(), 25),
  })
  expect((await apiTransition(suplente, id, 'en_progreso')).status()).toBe(200)
  expect((await apiUpload(suplente, id, 'evidencia-suplente.pdf')).status()).toBe(201)
  expect((await apiTransition(suplente, id, 'en_revision')).status()).toBe(200)
  expect((await apiTransition(titular, id, 'en_progreso', 'Falta un dato (comentario de prueba)')).status()).toBe(200)

  const other = await responsibleId(titular, plan, USERS.responsableSso.nombre)
  const patch = await titular.patch(`/api/v1/actions/${id}`, { data: { responsable_id: other } })
  expect(patch.status(), await patch.text()).toBe(200)
  const responsibleApi = await apiAs('responsableSso')
  expect((await apiUpload(responsibleApi, id, 'evidencia-nueva.pdf')).status()).toBe(201)
  expect((await apiTransition(responsibleApi, id, 'en_revision')).status()).toBe(200)

  const page = await pageAs('suplente')
  await page.goto(`/planes/${plan}?accion=${id}`)
  await expect(detailOf(page)).toContainText('En revisión')
  await expect(detailOf(page).getByRole('button', { name: 'Aprobar' })).toHaveCount(0)
  await expect(detailOf(page).getByRole('button', { name: 'Rechazar' })).toHaveCount(0)
  expect((await apiTransition(suplente, id, 'completada')).status()).toBe(403)

  expect((await apiTransition(titular, id, 'completada')).status()).toBe(200)
})
