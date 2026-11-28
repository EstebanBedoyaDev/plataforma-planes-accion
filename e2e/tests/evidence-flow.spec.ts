/** Flujo de evidencias (reglas de dominio 2): el responsable sube evidencia y envía a revisión; un aprobador rechaza
 * con comentario; el responsable vuelve a enviar; el aprobador aprueba → Completada. Quien subió no ve "Aprobar"
 * (solo el responsable puede subir: permissions.can_upload_evidence). */
import type { Page } from '@playwright/test'

import { addDays, plantToday, unique } from '../env.ts'
import { createAction, expect, planId, responsibleId, test } from '../fixtures.ts'
import { fakePdf } from '../helpers/pdf.ts'
import { PLANS, USERS } from '../helpers/users.ts'

/** Botón de transición en el detalle de la acción y su confirmación (otro diálogo con el mismo título). */
async function transition(page: Page, label: string, comment?: string) {
  await page.getByRole('dialog', { name: /^Acción n\.º/ }).getByRole('button', { name: label, exact: true }).click()
  const confirm = page.getByRole('dialog', { name: label, exact: true })
  if (comment) await confirm.getByLabel(/^Comentario/).fill(comment)
  await confirm.getByRole('button', { name: label, exact: true }).click()
  await expect(confirm).toBeHidden()
}

async function uploadPdf(page: Page, name: string) {
  const detail = page.getByRole('dialog', { name: /^Acción n\.º/ })
  const chooser = page.waitForEvent('filechooser')
  await detail.getByRole('button', { name: 'Adjuntar evidencia' }).click()
  await (await chooser).setFiles({ name, mimeType: 'application/pdf', buffer: fakePdf(`Evidencia ficticia ${name}`) })
  await expect(detail.getByText(name)).toBeVisible()
}

test('evidencia: enviar, rechazar con comentario, reenviar y aprobar', async ({ apiAs, pageAs }) => {
  const api = await apiAs('aprobador')
  const plan = await planId(api, PLANS.sso)
  const actionText = unique('Acción con evidencia')
  const id = await createAction(api, plan, {
    accion: actionText,
    responsable_id: await responsibleId(api, plan, USERS.responsableSso.nombre),
    fecha_limite: addDays(plantToday(), 25),
  })
  const url = `/planes/${plan}?accion=${id}`

  const responsible = await pageAs('responsableSso')
  await responsible.goto(url)
  const detail = responsible.getByRole('dialog', { name: /^Acción n\.º/ })
  await expect(detail).toContainText(actionText)
  await transition(responsible, 'Iniciar')
  await uploadPdf(responsible, 'evidencia-uno.pdf')
  await transition(responsible, 'Enviar a revisión')
  await expect(detail).toContainText('En revisión')
  await expect(detail.getByRole('button', { name: 'Aprobar' })).toHaveCount(0) // quien subió no aprueba

  const approver = await pageAs('aprobador')
  await approver.goto(url)
  await transition(approver, 'Rechazar', 'Falta la firma del supervisor (comentario de prueba)')
  await expect(approver.getByRole('dialog', { name: /^Acción n\.º/ })).toContainText('En progreso')

  await responsible.reload()
  await expect(detail).toContainText('Falta la firma del supervisor')
  await uploadPdf(responsible, 'evidencia-dos.pdf')
  await transition(responsible, 'Enviar a revisión')
  await expect(detail.getByRole('button', { name: 'Aprobar' })).toHaveCount(0)

  await approver.reload()
  await transition(approver, 'Aprobar')
  await expect(approver.getByRole('dialog', { name: /^Acción n\.º/ })).toContainText('Completada')
})
