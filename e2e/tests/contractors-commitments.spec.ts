/** Compromisos de contratistas como plan de acción (2026-12-08; reglas-negocio §11.10): el Aprobador elige la gestora en
 * «Revisores por tema», cada «No» aceptado es una acción del plan «Compromisos de contratistas», el «Sí» aceptado la
 * cierra sola y gerencia sin marca no ve el plan. Capturas en escritorio y 390 px. Datos ficticios @example.com. */
import path from 'node:path'

import type { APIRequestContext } from '@playwright/test'

import { addDays, plantToday, SHOTS_DIR, unique } from '../env.ts'
import { expect, test } from '../fixtures.ts'
import { fakePdf } from '../helpers/pdf.ts'

const VIEWPORTS = [
  { name: 'escritorio', width: 1280, height: 900 },
  { name: '390', width: 390, height: 844 },
]

async function submissionId(api: APIRequestContext, id: number, key: string): Promise<number> {
  const detail = (await (await api.get(`/api/v1/contratistas/${id}`)).json()) as {
    cuestionario: { secciones: { requisitos: { clave: string; envio: { id: number } | null }[] }[] }
  }
  const req = detail.cuestionario.secciones.flatMap((s) => s.requisitos).find((r) => r.clave === key)
  if (!req?.envio) throw new Error(`Sin envío en ${key}`)
  return req.envio.id
}

test('un «No» aceptado es una acción del plan de compromisos y el «Sí» aceptado la cierra', async ({
  apiAs,
  pageAs,
}) => {
  // El Aprobador elige (o confirma) a la gestora como responsable de los compromisos
  const page = await pageAs('aprobador')
  await page.goto('/contratistas/revisores')
  const select = page.getByRole('combobox', { name: 'Responsable de los compromisos' })
  await select.click()
  await page.getByRole('option', { name: 'Gestora de contratistas (prueba)' }).click()
  await expect(select).toHaveValue('Gestora de contratistas (prueba)')
  await expect(page.getByRole('link', { name: 'Ver el plan de compromisos' })).toBeVisible()

  // La gestora responde «No» con compromiso y Legal lo acepta
  const name = unique('Contratista compromisos')
  const gestora = await apiAs('gestora')
  const created = await gestora.post('/api/v1/contratistas', {
    data: { nombre: name, categorias: ['riego'], trabajadores_asignados: 5, alcance: 'servicio_general' },
  })
  expect(created.status(), await created.text()).toBe(201)
  const id = ((await created.json()) as { id: number }).id
  const promise = addDays(plantToday(), 45)
  const no = await gestora.post(`/api/v1/contratistas/${id}/requisitos/legal.patente/respuesta`, {
    data: { respuesta: 'no', compromiso: promise },
  })
  expect(no.status(), await no.text()).toBe(200)
  const legal = await apiAs('revisorLegal')
  const accepted = await legal.post(`/api/v1/contratistas/envios/${await submissionId(gestora, id, 'legal.patente')}/aceptar`)
  expect(accepted.status(), await accepted.text()).toBe(200)

  // La acción está en el plan, a nombre de la gestora
  const summary = (await (await gestora.get('/api/v1/contratistas/resumen')).json()) as {
    compromisos: { abiertos: number; plan_id: number }
  }
  const planId = summary.compromisos.plan_id
  expect(summary.compromisos.abiertos).toBeGreaterThanOrEqual(1)
  const finding = `${name}: falta Patente de comercio`
  for (const vp of VIEWPORTS) {
    const view = await pageAs('gestora', { viewport: { width: vp.width, height: vp.height } })
    await view.goto('/contratistas')
    await expect(view.getByText(/^Compromisos: \d+ abiertos?/)).toBeVisible()
    await view.screenshot({ path: path.join(SHOTS_DIR, vp.name, 'contratistas-compromisos.png'), fullPage: true })
    await view.getByRole('link', { name: 'Ver el plan de compromisos' }).click()
    await expect(view.getByRole('heading', { level: 1, name: 'Compromisos de contratistas' })).toBeVisible()
    await expect(view.getByText('Presentar Patente de comercio', { exact: true }).filter({ visible: true }).first()).toBeVisible()
    await view.screenshot({ path: path.join(SHOTS_DIR, vp.name, 'plan-compromisos.png'), fullPage: true })
    await view.close()
  }
  await page.screenshot({ path: path.join(SHOTS_DIR, 'escritorio', 'contratistas-responsable-compromisos.png') })

  // Gerencia sin marca no ve el plan
  const gerencia = await apiAs('gerencia')
  expect((await gerencia.get(`/api/v1/plans/${planId}`)).status()).toBe(404)

  // Llega el documento: Legal lo acepta y la acción queda completada
  const up = await gestora.post(`/api/v1/contratistas/${id}/requisitos/legal.patente/archivos`, {
    multipart: { archivo: { name: 'patente.pdf', mimeType: 'application/pdf', buffer: fakePdf(`Patente ${name}`) } },
  })
  expect(up.status(), await up.text()).toBe(201)
  const yes = await legal.post(`/api/v1/contratistas/envios/${await submissionId(gestora, id, 'legal.patente')}/aceptar`)
  expect(yes.status(), await yes.text()).toBe(200)
  const plan = (await (await gestora.get(`/api/v1/plans/${planId}`)).json()) as {
    acciones: { hallazgo: string | null; estado: string; nota_cumplimiento?: string | null }[]
  }
  const action = plan.acciones.find((a) => a.hallazgo === finding)
  expect(action?.estado).toBe('completada')
})
