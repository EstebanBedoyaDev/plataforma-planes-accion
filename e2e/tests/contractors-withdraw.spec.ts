/** Contratistas, fase 11 (reglas-negocio §11.5 y §11.7): quitar un archivo subido por error (con confirmación; el
 * último devuelve el requisito a «Lo que falta»), retirar una respuesta sin archivo y pedir un solo documento por
 * WhatsApp o correo. Capturas en escritorio y 390 px. Datos ficticios @example.com. */
import path from 'node:path'

import { SHOTS_DIR, unique } from '../env.ts'
import { expect, test } from '../fixtures.ts'
import { fakePdf } from '../helpers/pdf.ts'

const VIEWPORTS = [
  { name: 'escritorio', width: 1280, height: 900 },
  { name: '390', width: 390, height: 844 },
]

test('quitar lo subido por error y pedir un solo documento', async ({ apiAs, pageAs }) => {
  const name = unique('Contratista quitar')
  const gestoraApi = await apiAs('gestora')
  const created = await gestoraApi.post('/api/v1/contratistas', {
    data: {
      nombre: name,
      categorias: ['riego'],
      trabajadores_asignados: 5,
      alcance: 'servicio_general',
      contacto: 'Persona Ficticia',
      telefono: '5555-0000',
      correo: 'contacto.ficticio@example.com',
    },
  })
  expect(created.status(), await created.text()).toBe(201)
  const id = ((await created.json()) as { id: number }).id
  for (const [i, label] of ['uno', 'dos'].entries()) {
    const up = await gestoraApi.post(`/api/v1/contratistas/${id}/requisitos/legal.rtu/archivos`, {
      multipart: { archivo: { name: `rtu-${i + 1}.pdf`, mimeType: 'application/pdf', buffer: fakePdf(label) } },
    })
    expect(up.status(), await up.text()).toBe(201)
  }
  const no = await gestoraApi.post(`/api/v1/contratistas/${id}/requisitos/sso.matriz_peligros/respuesta`, {
    data: { respuesta: 'na', nota: 'Respuesta por error (prueba)' },
  })
  expect(no.status(), await no.text()).toBe(200)

  const page = await pageAs('gestora')
  await page.goto(`/contratistas/${id}`)
  await page.getByText(/^Por revisar \(\d+\)$/).click()
  const rtu = page.getByRole('group', { name: 'Constancia RTU' })
  await page.screenshot({ path: path.join(SHOTS_DIR, 'escritorio', 'contratista-quitar-archivo.png'), fullPage: true })

  // Quitar uno: el otro sigue por revisar
  await rtu.getByRole('button', { name: 'Quitar rtu-1.pdf' }).click()
  const dialog = page.getByRole('dialog', { name: 'Quitar archivo' })
  await dialog.getByRole('button', { name: 'Quitar archivo' }).click()
  await expect(dialog).toBeHidden()
  await expect(rtu.getByText('rtu-1.pdf')).toHaveCount(0)
  await expect(rtu.getByText('rtu-2.pdf')).toBeVisible()

  // Quitar el último: vuelve a «Lo que falta»
  await rtu.getByRole('button', { name: 'Quitar rtu-2.pdf' }).click()
  await expect(dialog.getByText('Es el único')).toBeVisible()
  await dialog.getByRole('button', { name: 'Quitar archivo' }).click()
  await expect(dialog).toBeHidden()
  await page.getByText(/^Lo que falta \(\d+\)$/).click()
  await expect(page.getByRole('group', { name: 'Constancia RTU' }).getByText('Sin respuesta')).toBeVisible()

  // Retirar una respuesta sin archivo
  await page.getByText(/^Todo \(\d+\)$/).click()
  const matriz = page.getByRole('group', { name: 'Matriz de peligros' })
  await matriz.getByRole('button', { name: 'Retirar respuesta' }).click()
  await page.getByRole('dialog', { name: 'Retirar respuesta' }).getByRole('button', { name: 'Retirar respuesta' }).click()
  await expect(matriz.getByText('Sin respuesta')).toBeVisible()

  // Pedir un solo documento: el mensaje nombra solo ese requisito
  const wa = await page.getByRole('link', { name: 'Pedir por WhatsApp: Constancia RTU' }).getAttribute('href')
  const text = decodeURIComponent(wa!.split('text=')[1])
  expect(text).toContain('nos falta este documento: Constancia RTU.')
  expect(text).not.toContain('Matriz de peligros')
  const mail = await page.getByRole('link', { name: 'Pedir por correo: Constancia RTU' }).getAttribute('href')
  expect(new URL(mail!).searchParams.get('subject')).toBe(`Documento pendiente: Constancia RTU — ${name}`)
  await expect(page.getByRole('link', { name: 'Pedir por WhatsApp', exact: true })).toBeVisible() // los generales siguen

  for (const vp of VIEWPORTS) {
    const p = await pageAs('gestora', { viewport: { width: vp.width, height: vp.height } })
    await p.goto(`/contratistas/${id}`)
    if (vp.width === 390) await p.getByRole('group', { name: 'Constancia RTU' }).getByRole('button', { expanded: false }).click()
    await expect(p.getByRole('link', { name: 'Pedir por correo: Constancia RTU' })).toBeVisible()
    await p.screenshot({ path: path.join(SHOTS_DIR, vp.name, 'contratista-pedir-uno.png'), fullPage: true })
    await p.close()
  }
})
