/** Avisos (reglas-negocio §5): la campana muestra la asignación; el job de avisos con día simulado envía, según la
 * API de Mailpit, un solo correo por persona y ninguno lleva el texto de la acción ni del hallazgo. */
import { addDays, plantToday, unique } from '../env.ts'
import { createAction, expect, planId, responsibleId, test } from '../fixtures.ts'
import { clearMail, listMail, readMail } from '../helpers/mailpit.ts'
import { runAlertsJob } from '../helpers/python.ts'
import { PLANS, USERS } from '../helpers/users.ts'

test('campana con el aviso de asignación y un solo correo por persona, sin textos', async ({ apiAs, pageAs }) => {
  const api = await apiAs('aprobador')
  const plan = await planId(api, PLANS.rh)
  const actionText = unique('Texto confidencial de la acción')
  const findingText = unique('Texto confidencial del hallazgo')
  await createAction(api, plan, {
    accion: actionText,
    hallazgo: findingText,
    responsable_id: await responsibleId(api, plan, USERS.responsable.nombre),
    fecha_limite: addDays(plantToday(), 5),
  })

  const page = await pageAs('responsable')
  await page.getByRole('button', { name: /^Avisos: \d+ sin leer/ }).click()
  await expect(page.getByRole('button', { name: /^Acción asignada/ }).first()).toBeVisible()

  await clearMail()
  await runAlertsJob(plantToday())
  const mails = await listMail()
  expect(mails.length).toBeGreaterThan(0)

  const recipients = mails.flatMap((m) => m.To.map((t) => t.Address.toLowerCase()))
  const repeated = recipients.filter((r, i) => recipients.indexOf(r) !== i)
  expect(repeated, 'personas con más de un correo').toEqual([])
  expect(recipients).toContain(USERS.responsable.email)

  for (const m of mails) {
    const full = await readMail(m.ID)
    // Se busca el sufijo único (ASCII, E2E-…): una tilde codificada como entidad en el HTML no lo esconde
    for (const secret of [actionText, findingText].map((t) => t.slice(t.indexOf('E2E-')))) {
      expect(full.Subject).not.toContain(secret)
      expect(full.Text).not.toContain(secret)
      expect(full.HTML).not.toContain(secret)
    }
  }
})
