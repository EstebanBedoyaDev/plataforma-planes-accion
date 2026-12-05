/** Reprogramar en bloque (decisión del cliente, 2026-12-05; reglas-negocio §1.1): el Aprobador lleva las acciones
 * abiertas que se ven a una fecha nueva con motivo; las cerradas quedan fuera y cada responsable recibe un solo aviso.
 * Plan propio, creado para la prueba, para no mover las fechas de los demás escenarios. Capturas en e2e/capturas/. */
import path from 'node:path'

import type { APIRequestContext } from '@playwright/test'

import { addDays, plantToday, SHOTS_DIR, unique } from '../env.ts'
import { createAction, expect, planId, responsibleId, test } from '../fixtures.ts'
import { PLANS, USERS } from '../helpers/users.ts'

async function newPlanWithActions(api: APIRequestContext) {
  const sso = await planId(api, PLANS.sso)
  const departamento = ((await (await api.get(`/api/v1/plans/${sso}`)).json()) as { departamento_id: number })
    .departamento_id
  const today = plantToday()
  const titulo = unique('Plan para reprogramar')
  const created = await api.post('/api/v1/plans', {
    data: {
      departamento_id: departamento,
      titulo,
      fecha_inicio: today,
      fecha_fin: addDays(today, 180),
    },
  })
  expect(created.status(), await created.text()).toBe(201)
  const plan = ((await created.json()) as { id: number }).id
  const responsable_id = await responsibleId(api, plan, USERS.responsableSso.nombre)
  const ids = []
  for (const n of [1, 2, 3]) {
    ids.push(
      await createAction(api, plan, {
        accion: unique(`Acción por reprogramar ${n}`),
        responsable_id,
        fecha_limite: addDays(today, 10 * n),
      }),
    )
  }
  const cancel = await api.post(`/api/v1/actions/${ids[2]}/transicion`, {
    data: { destino: 'cancelada', comentario: 'Ya no aplica (prueba)' },
  })
  expect(cancel.status(), await cancel.text()).toBe(200)
  return { plan, ids, titulo }
}

function ddmmyyyy(iso: string): string {
  const [y, m, d] = iso.split('-')
  return `${d}/${m}/${y}`
}

test('el Aprobador reprograma las abiertas con motivo y el responsable recibe un solo aviso', async ({
  apiAs,
  pageAs,
}) => {
  const api = await apiAs('aprobador')
  const { plan, ids, titulo } = await newPlanWithActions(api)
  const newDate = addDays(plantToday(), 90)

  const page = await pageAs('aprobador')
  await page.goto(`/planes/${plan}`)
  await page.getByRole('button', { name: 'Reprogramar', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: 'Reprogramar acciones' })
  await expect(dialog.getByText(/Se reprogramarán 2 acciones/)).toBeVisible()
  await expect(dialog.getByText(/Quedan fuera 1 acción/)).toBeVisible()
  const submit = dialog.getByRole('button', { name: /^Reprogramar \d+ acci/ })
  await expect(submit).toBeDisabled() // sin fecha ni motivo
  await dialog.getByLabel('Nueva fecha límite').fill(newDate)
  await dialog.getByLabel('Motivo del cambio de fecha').fill('Retraso del contratista (prueba)')
  await page.screenshot({ path: path.join(SHOTS_DIR, 'escritorio', 'reprogramar.png') })
  await submit.click()
  await expect(dialog).toBeHidden()

  const detail = (await (await api.get(`/api/v1/plans/${plan}`)).json()) as {
    acciones: { id: number; fecha_limite: string; fecha_limite_original: string }[]
  }
  const byId = new Map(detail.acciones.map((a) => [a.id, a]))
  expect(byId.get(ids[0])?.fecha_limite).toBe(newDate)
  expect(byId.get(ids[1])?.fecha_limite).toBe(newDate)
  expect(byId.get(ids[0])?.fecha_limite_original).toBe(addDays(plantToday(), 10)) // la original no cambia
  expect(byId.get(ids[2])?.fecha_limite).toBe(addDays(plantToday(), 30)) // la cancelada no se toca
  await expect(page.getByText(ddmmyyyy(newDate)).first()).toBeVisible()

  const resp = await pageAs('responsableSso')
  await resp.getByRole('button', { name: /^Avisos: \d+ sin leer/ }).click()
  // Uno solo para las dos acciones del plan (nunca uno por acción)
  const notice = resp.getByRole('button', { name: /^Fechas límite reprogramadas/ }).filter({ hasText: titulo })
  await expect(notice).toHaveCount(1)
  await expect(notice).toContainText(`2 acciones · nueva fecha ${ddmmyyyy(newDate)}`)
})

test('la API rechaza reprogramar a quien no edita acciones', async ({ apiAs }) => {
  const { plan, ids } = await newPlanWithActions(await apiAs('aprobador'))
  const body = { acciones: [ids[0]], fecha_limite: addDays(plantToday(), 60), motivo: 'Prueba' }
  for (const role of ['jefe', 'gerencia', 'responsableSso'] as const) {
    const r = await (await apiAs(role)).post(`/api/v1/plans/${plan}/reprogramar`, { data: body })
    expect([403, 404], `${role}: ${r.status()}`).toContain(r.status())
  }
})

test('reprogramar toca solo lo que dejan ver los filtros (por finca)', async ({ apiAs, pageAs }) => {
  const api = await apiAs('aprobador')
  const { plan, ids } = await newPlanWithActions(api)
  // Dos abiertas: una en cada finca (la tercera está cancelada)
  for (const [id, finca] of [
    [ids[0], 'Finca Ficticia Norte'],
    [ids[1], 'Finca Ficticia Sur'],
  ] as const) {
    const r = await api.patch(`/api/v1/actions/${id}`, { data: { finca } })
    expect(r.status(), await r.text()).toBe(200)
  }
  const newDate = addDays(plantToday(), 75)
  const page = await pageAs('aprobador')
  await page.goto(`/planes/${plan}?finca=${encodeURIComponent('Finca Ficticia Norte')}`)
  await page.getByRole('button', { name: 'Reprogramar', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: 'Reprogramar acciones' })
  await expect(dialog.getByText(/Se reprogramarán 1 acción/)).toBeVisible()
  await dialog.getByLabel('Nueva fecha límite').fill(newDate)
  await dialog.getByLabel('Motivo del cambio de fecha').fill('Lluvias en la finca (prueba)')
  await dialog.getByRole('button', { name: /^Reprogramar 1 acci/ }).click()
  await expect(dialog).toBeHidden()

  const detail = (await (await api.get(`/api/v1/plans/${plan}`)).json()) as {
    acciones: { id: number; fecha_limite: string }[]
  }
  const due = new Map(detail.acciones.map((a) => [a.id, a.fecha_limite]))
  expect(due.get(ids[0])).toBe(newDate)
  expect(due.get(ids[1])).toBe(addDays(plantToday(), 20)) // la de la otra finca no cambia
})
