/** Contratistas, etapa 2 (2026-12-08; reglas-negocio §11.5–§11.8): «Vence el» al subir y al aceptar, chips «Vence
 * pronto» en la ficha y en la lista, y reabrir un requisito aceptado (Aprobador, con motivo). Capturas en escritorio y
 * 390 px. Datos ficticios @example.com del seed. */
import path from 'node:path'

import { addDays, plantToday, SHOTS_DIR, unique } from '../env.ts'
import { expect, test } from '../fixtures.ts'
import { fakePdf } from '../helpers/pdf.ts'

const VIEWPORTS = [
  { name: 'escritorio', width: 1280, height: 900 },
  { name: '390', width: 390, height: 844 },
]

test('«Vence el», chips de vencimiento y reabrir un requisito aceptado', async ({ apiAs, pageAs }) => {
  const name = unique('Contratista vencimientos')
  const gestoraApi = await apiAs('gestora')
  const created = await gestoraApi.post('/api/v1/contratistas', {
    data: { nombre: name, categorias: ['riego'], trabajadores_asignados: 5, alcance: 'servicio_general' },
  })
  expect(created.status(), await created.text()).toBe(201)
  const id = ((await created.json()) as { id: number }).id

  // La gestora sube la patente con «Vence el» en 60 días
  const up = await gestoraApi.post(`/api/v1/contratistas/${id}/requisitos/legal.patente/archivos`, {
    multipart: {
      archivo: { name: 'patente.pdf', mimeType: 'application/pdf', buffer: fakePdf('Patente ficticia') },
      vence: addDays(plantToday(), 60),
    },
  })
  expect(up.status(), await up.text()).toBe(201)

  // Legal la acepta en la bandeja y corrige la fecha a 20 días: queda «Vence pronto»
  const legal = await pageAs('revisorLegal')
  await legal.goto('/contratistas/revisar')
  await legal.getByRole('button').filter({ hasText: name }).filter({ hasText: 'Patente de comercio' }).click()
  const vence = legal.getByLabel('Vence el (opcional)')
  await expect(vence).toHaveValue(addDays(plantToday(), 60))
  await vence.fill(addDays(plantToday(), 20))
  await legal.getByRole('button', { name: 'Aceptar' }).click()
  await expect(legal.getByRole('button').filter({ hasText: name }).filter({ hasText: 'Patente' })).toHaveCount(0)

  for (const vp of VIEWPORTS) {
    const page = await pageAs('aprobador', { viewport: { width: vp.width, height: vp.height } })
    await page.goto('/contratistas')
    const card = page.locator('.mantine-Card-root').filter({ has: page.getByRole('link', { name }) })
    await expect(card.getByText('1 vence pronto')).toBeVisible()
    await page.screenshot({ path: path.join(SHOTS_DIR, vp.name, 'contratistas-vence-pronto.png'), fullPage: true })
    await page.goto(`/contratistas/${id}`)
    await page.getByText(/^Todo \(\d+\)$/).click()
    const patente = page.getByRole('group', { name: 'Patente de comercio' })
    if (vp.width === 390) await patente.getByRole('button', { expanded: false }).click()
    await expect(patente.getByText('Vence pronto')).toBeVisible()
    await expect(patente.getByText(/^Vence el \d{2}\/\d{2}\/\d{4}$/)).toBeVisible()
    await page.screenshot({ path: path.join(SHOTS_DIR, vp.name, 'contratista-vence-pronto.png'), fullPage: true })
    await page.close()
  }

  // El Aprobador la reabre con motivo: vuelve a «Lo que falta»
  const page = await pageAs('aprobador')
  await page.goto(`/contratistas/${id}`)
  await page.getByText(/^Todo \(\d+\)$/).click()
  const patente = page.getByRole('group', { name: 'Patente de comercio' })
  await patente.getByRole('button', { name: 'Reabrir' }).click()
  const dialog = page.getByRole('dialog', { name: 'Reabrir requisito' })
  await dialog.getByLabel(/Motivo para reabrir/).fill('La patente no corresponde a la razón social (prueba)')
  await page.screenshot({ path: path.join(SHOTS_DIR, 'escritorio', 'contratista-reabrir.png'), fullPage: true })
  await dialog.getByRole('button', { name: 'Reabrir' }).click()
  await expect(dialog).toBeHidden()
  await expect(patente.getByText('Reabierto', { exact: true })).toBeVisible()
  await expect(patente.getByText(/Reabierto por .+: La patente no corresponde/)).toBeVisible()
  await page.getByText(/^Lo que falta \(\d+\)$/).click()
  await expect(page.getByRole('group', { name: 'Patente de comercio' })).toBeVisible()

  // La gestora no ve «Reabrir» (solo el Aprobador)
  const gestora = await pageAs('gestora')
  await gestora.goto(`/contratistas/${id}`)
  await gestora.getByText(/^Todo \(\d+\)$/).click()
  await expect(gestora.getByRole('button', { name: 'Reabrir' })).toHaveCount(0)
})
