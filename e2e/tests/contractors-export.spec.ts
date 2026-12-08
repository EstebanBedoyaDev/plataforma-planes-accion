/** Exportación de contratistas para auditoría (2026-12-08; reglas-negocio §11.11): «Exportar Excel» en la lista y
 * «Descargar expediente» (ZIP) en la ficha; revisores de otros temas no exportan el Excel. Capturas en escritorio y
 * 390 px. Datos ficticios @example.com. */
import path from 'node:path'

import { SHOTS_DIR, unique } from '../env.ts'
import { expect, test } from '../fixtures.ts'
import { fakePdf } from '../helpers/pdf.ts'

const VIEWPORTS = [
  { name: 'escritorio', width: 1280, height: 900 },
  { name: '390', width: 390, height: 844 },
]

test('el Aprobador exporta el Excel y descarga el expediente de un contratista', async ({ apiAs, pageAs }) => {
  const name = unique('Contratista exportable')
  const gestora = await apiAs('gestora')
  const created = await gestora.post('/api/v1/contratistas', {
    data: { nombre: name, categorias: ['riego'], trabajadores_asignados: 5, alcance: 'servicio_general' },
  })
  expect(created.status(), await created.text()).toBe(201)
  const id = ((await created.json()) as { id: number }).id
  const up = await gestora.post(`/api/v1/contratistas/${id}/requisitos/legal.patente/archivos`, {
    multipart: { archivo: { name: 'patente.pdf', mimeType: 'application/pdf', buffer: fakePdf(`Patente ${name}`) } },
  })
  expect(up.status(), await up.text()).toBe(201)

  for (const vp of VIEWPORTS) {
    const page = await pageAs('aprobador', { viewport: { width: vp.width, height: vp.height } })
    await page.goto('/contratistas')
    const exportButton = page.getByRole('button', { name: 'Exportar Excel' })
    await expect(exportButton).toBeVisible()
    await page.screenshot({ path: path.join(SHOTS_DIR, vp.name, 'contratistas-exportar.png'), fullPage: true })
    const [excel] = await Promise.all([page.waitForEvent('download'), exportButton.click()])
    expect(excel.suggestedFilename()).toMatch(/^contratistas-\d{4}-\d{2}-\d{2}\.xlsx$/)

    await page.goto(`/contratistas/${id}`)
    const dossierButton = page.getByRole('button', { name: 'Descargar expediente' })
    await expect(dossierButton).toBeVisible()
    await page.screenshot({ path: path.join(SHOTS_DIR, vp.name, 'contratista-expediente.png') })
    const [zip] = await Promise.all([page.waitForEvent('download'), dossierButton.click()])
    expect(zip.suggestedFilename()).toBe(`expediente-contratista-${id}.zip`)
    await page.close()
  }

  // Un revisor de SSO no exporta el Excel (ni ve el botón), pero sí el expediente con lo suyo
  const sso = await apiAs('revisorSso')
  expect((await sso.get('/api/v1/contratistas/exportar')).status()).toBe(403)
  const ssoPage = await pageAs('revisorSso')
  await ssoPage.goto('/contratistas')
  await expect(ssoPage.getByRole('heading', { level: 1, name: 'Contratistas' })).toBeVisible()
  await expect(ssoPage.getByRole('button', { name: 'Exportar Excel' })).toHaveCount(0)
  expect((await sso.get(`/api/v1/contratistas/${id}/expediente`)).status()).toBe(200)
})
