/** Contratistas, etapa 1 (reglas-negocio §11): importar la plantilla oficial, ficha y contrato, quién ve el
 * contrato, revisores por tema, marcas en Usuarios y capturas de las pantallas nuevas (escritorio y 390 px). Datos
 * ficticios @example.com del seed. */
import path from 'node:path'

import type { APIRequestContext, Page } from '@playwright/test'

import { addDays, plantToday, SHOTS_DIR, TMP_DIR, unique } from '../env.ts'
import { expect, pick, test } from '../fixtures.ts'
import { fakePdf } from '../helpers/pdf.ts'
import { python } from '../helpers/python.ts'
import { CONTRACTOR } from '../helpers/users.ts'

async function contractorId(api: APIRequestContext, name: string): Promise<number> {
  const r = await api.get('/api/v1/contratistas?incluir_inactivos=true')
  expect(r.ok()).toBeTruthy()
  const found = ((await r.json()) as { id: number; nombre: string }[]).find((c) => c.nombre === name)
  if (!found) throw new Error(`No se encontró el contratista «${name}»`)
  return found.id
}

test('la gestora importa la plantilla: omite la empresa ya registrada y crea las nuevas', async ({ pageAs }) => {
  const stamp = unique('').trim()
  const file = path.join(TMP_DIR, `contratistas-${Date.now()}.xlsx`)
  await python([path.join(import.meta.dirname, '..', 'helpers', 'make_contractors.py'), file, stamp, CONTRACTOR])

  const page = await pageAs('gestora')
  await page.goto('/contratistas')
  await page.getByRole('link', { name: 'Importar' }).click()
  const main = page.getByRole('main')
  await main.locator('input[type=file]').setInputFiles(file)
  await main.getByRole('button', { name: 'Ver vista previa' }).click()

  await expect(main.getByText(/2 contratista\(s\) nuevo\(s\), 1 fila\(s\) omitida\(s\)/)).toBeVisible()
  await expect(main.getByText(/Ya está registrada en la plataforma/)).toBeVisible()
  await expect(main.getByText(/servicio general/i).first()).toBeVisible()
  await expect(main.getByRole('cell', { name: `Riegos Importados ${stamp}` })).toBeVisible()
  await main.getByRole('button', { name: 'Continuar' }).click()

  const confirm = main.getByRole('button', { name: 'Importar', exact: true })
  await expect(confirm).toBeDisabled() // hay omitidas: hay que aceptarlo
  await main.getByRole('checkbox', { name: /Importar sin las 1 fila/ }).check()
  await confirm.click()

  await expect(page).toHaveURL(/\/contratistas$/)
  await page.getByRole('tab', { name: /^Riego/ }).click()
  await expect(page.getByRole('link', { name: `Riegos Importados ${stamp}` })).toBeVisible()
  await page.getByRole('textbox', { name: 'Buscar contratista' }).fill(`comedor importado ${stamp}`)
  await page.getByRole('tab', { name: /^Todas/ }).click()
  await expect(page.getByRole('link', { name: `Comedor Importado ${stamp}` })).toBeVisible()
  await expect(page.getByRole('link', { name: `Riegos Importados ${stamp}` })).toHaveCount(0)
})

test('ficha y contrato: la gestora edita y sube el PDF; Legal lo ve y SSO no', async ({ apiAs, pageAs }) => {
  const name = unique('Contratista de prueba')
  const gestoraApi = await apiAs('gestora')
  const created = await gestoraApi.post('/api/v1/contratistas', {
    data: { nombre: name, categorias: ['seguridad'], telefono: '5555-0110', correo: 'ficha@example.com' },
  })
  expect(created.status(), await created.text()).toBe(201)
  const id = ((await created.json()) as { id: number }).id

  const page = await pageAs('gestora')
  await page.goto(`/contratistas/${id}`)
  await expect(page.getByRole('heading', { level: 1, name })).toBeVisible()
  await page.getByRole('button', { name: 'Editar ficha' }).click()
  const dialog = page.getByRole('dialog', { name: 'Editar ficha' })
  await dialog.getByLabel(/^Trabajadores asignados al servicio/).fill('12')
  await pick(dialog, /^Alcance de la actividad/, 'Servicio general')
  await dialog.getByRole('button', { name: 'Guardar cambios' }).click()
  await expect(dialog).toBeHidden()
  await expect(page.getByText('12', { exact: true })).toBeVisible()

  await page.getByRole('button', { name: 'Subir contrato' }).click()
  const upload = page.getByRole('dialog', { name: 'Subir contrato' })
  const today = plantToday()
  await upload.getByLabel(/^Número de contrato/).fill('CT-001')
  await upload.getByLabel(/^Vigente desde/).fill(today)
  await upload.getByLabel(/^Vigente hasta/).fill(addDays(today, 365))
  await upload
    .locator('input[type=file]')
    .setInputFiles({ name: 'contrato.pdf', mimeType: 'application/pdf', buffer: fakePdf('Contrato ficticio') })
  await upload.getByRole('button', { name: 'Subir contrato' }).click()
  await expect(upload).toBeHidden()
  await expect(page.getByText('CT-001')).toBeVisible()

  const legal = await pageAs('revisorLegal')
  await legal.goto(`/contratistas/${id}`)
  await expect(legal.getByRole('heading', { level: 1, name })).toBeVisible()
  await expect(legal.getByText('CT-001')).toBeVisible()
  await expect(legal.getByRole('button', { name: 'Editar ficha' })).toHaveCount(0)

  const sso = await pageAs('revisorSso')
  await sso.goto(`/contratistas/${id}`)
  await expect(sso.getByRole('heading', { level: 1, name })).toBeVisible()
  await expect(sso.getByRole('heading', { name: 'Contrato' })).toHaveCount(0)
  const contracts = ((await (await legal.request.get(`/api/v1/contratistas/${id}`)).json()) as {
    contratos: { id: number }[]
  }).contratos
  const denied = await sso.request.get(`/api/v1/contratistas/contratos/${contracts[0].id}/archivo`)
  expect(denied.status()).toBe(403)
})

test('gerencia y los responsables no ven el módulo', async ({ pageAs }) => {
  for (const role of ['gerencia', 'responsable'] as const) {
    const page = await pageAs(role)
    await page.goto('/')
    await expect(page.getByRole('link', { name: 'Inicio' })).toBeVisible()
    await expect(page.getByRole('link', { name: 'Contratistas' })).toHaveCount(0)
    await page.goto('/contratistas')
    await expect(page.getByText('No tienes acceso a esta sección.')).toBeVisible()
  }
})

test('el Aprobador da la marca de revisor en Usuarios y asigna el tema', async ({ apiAs, pageAs }) => {
  const email = `revisor.${Date.now()}@example.com`
  const nombre = unique('Revisor nuevo')
  const api = await apiAs('aprobador')
  const created = await api.post('/api/v1/users', {
    data: { nombre, email, rol_global: 'usuario', departamentos: [] },
  })
  expect(created.status(), await created.text()).toBe(201)

  const page = await pageAs('aprobador')
  await page.goto('/usuarios')
  await page.getByRole('row').filter({ hasText: email }).getByRole('button', { name: 'Editar' }).click()
  const dialog = page.getByRole('dialog', { name: 'Editar usuario' })
  await dialog.getByRole('checkbox', { name: 'Revisor de contratistas' }).check()
  await expect(dialog.getByText('Al guardar se cerrarán las sesiones abiertas de esta persona.')).toBeVisible()
  await dialog.getByRole('button', { name: 'Guardar cambios' }).click()
  await expect(dialog).toBeHidden()

  await page.goto('/contratistas/revisores')
  const ambiental = page.getByRole('combobox', { name: 'Revisores de Ambiental' })
  await ambiental.click()
  await page.getByRole('option', { name: nombre, exact: true }).click()
  await page.keyboard.press('Escape')
  await expect
    .poll(async () => {
      const r = (await (await api.get('/api/v1/contratistas/revisores')).json()) as {
        temas: { tema: string; revisores: { nombre: string }[] }[]
      }
      return r.temas.find((t) => t.tema === 'ambiental')?.revisores.map((p) => p.nombre) ?? []
    })
    .toContain(nombre)
  await page.reload()
  await expect(page.getByText(nombre, { exact: true }).first()).toBeVisible()
})

const VIEWPORTS = [
  { name: 'escritorio', width: 1280, height: 900 },
  { name: '390', width: 390, height: 844 },
] as const

async function sideScroll(page: Page): Promise<number> {
  return page.evaluate(() => {
    const doc = document.documentElement
    return Math.max(doc.scrollWidth - doc.clientWidth, document.body.scrollWidth - document.body.clientWidth)
  })
}

for (const vp of VIEWPORTS) {
  test(`pantallas de contratistas a ${vp.name}`, async ({ apiAs, pageAs }) => {
    const id = await contractorId(await apiAs('aprobador'), CONTRACTOR)
    const screens = [
      { name: 'contratistas', url: '/contratistas', ready: 'Contratistas' },
      { name: 'contratista', url: `/contratistas/${id}`, ready: CONTRACTOR },
      { name: 'contratistas-revisores', url: '/contratistas/revisores', ready: 'Revisores por tema' },
      { name: 'contratistas-importar', url: '/contratistas/importar', ready: 'Importar contratistas desde Excel' },
    ]
    const page = await pageAs('aprobador', { viewport: vp })
    for (const s of screens) {
      await test.step(s.name, async () => {
        await page.goto(s.url)
        await expect(page.getByRole('heading', { level: 1, name: s.ready })).toBeVisible()
        await page.waitForLoadState('networkidle')
        await page.screenshot({ path: path.join(SHOTS_DIR, vp.name, `${s.name}.png`), fullPage: true })
        if (vp.width === 390) {
          expect(await sideScroll(page), `${s.name} se desplaza de lado a 390 px`).toBeLessThanOrEqual(0)
        }
      })
    }
    // El formulario de la ficha (modal a pantalla completa en el celular)
    await page.goto(`/contratistas/${id}`)
    await page.getByRole('button', { name: 'Editar ficha' }).click()
    await expect(page.getByRole('dialog', { name: 'Editar ficha' })).toBeVisible()
    await page.screenshot({ path: path.join(SHOTS_DIR, vp.name, 'contratista-ficha.png'), fullPage: true })
  })
}

test('la gestora entra con su marca (menú y lista)', async ({ pageAs }) => {
  const page = await pageAs('gestora')
  await page.goto('/')
  await page.getByRole('link', { name: 'Contratistas' }).first().click()
  await expect(page.getByRole('heading', { level: 1, name: 'Contratistas' })).toBeVisible()
  await expect(page.getByRole('link', { name: CONTRACTOR })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Revisores por tema' })).toHaveCount(0)
})
