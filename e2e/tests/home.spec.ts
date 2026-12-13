/** Inicio por rol (rediseño pedido por el cliente, 2026-11-29): saludo con «Hoy, …», cuenta regresiva, tarjetas de
 * entrada del alcance de cada uno (una fila por tipo de tablero que ve) enlazadas a la vista filtrada, accesos rápidos
 * según permisos, cumplimiento por departamento, próximos vencimientos y «Mis acciones abiertas». Sin «Por revisar».
 * Capturas en escritorio y 390 px. */
import path from 'node:path'

import type { Page } from '@playwright/test'

import { SHOTS_DIR } from '../env.ts'
import { expect, test } from '../fixtures.ts'
import type { Role } from '../helpers/users.ts'

const quick = (page: Page) => page.getByRole('region', { name: 'Accesos rápidos' })
const ENTRY = ['N.º de actividades', 'Completadas', 'En proceso', 'Sin empezar', 'Atrasadas']

test('aprobador: dos filas de tarjetas, accesos con Importar y sin «Por revisar»', async ({ pageAs }) => {
  const page = await pageAs('aprobador')
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1, name: /^Bienvenido/ })).toBeVisible()
  await expect(page.getByText(/^Hoy, \S+ \d+ de \S+ de \d{4}$/)).toBeVisible()
  // Cuenta regresiva mínima (ajustes del cliente, 2026-11-29): casillas flip y «Faltan N días · fecha», sin título ni plan
  const countdown = page.getByRole('region', { name: 'Cuenta regresiva' })
  await expect(countdown.locator('[data-countdown]')).toBeVisible()
  await expect(countdown).not.toContainText('Hasta la finalización')
  await expect(countdown).not.toContainText(/Día \d+ de \d+|del tiempo/)
  for (const tipo of ['Áreas', 'Infraestructura']) {
    const row = page.getByRole('region', { name: `Resumen de ${tipo}` })
    // Primero «N.º de actividades» y después «Cumplimiento a la fecha»; sin textos de apoyo
    const labels = await row.getByRole('link').evaluateAll((els) => els.map((el) => el.firstElementChild?.textContent))
    expect(labels).toEqual(['N.º de actividades', 'Cumplimiento a la fecha', ...ENTRY.slice(1)])
    await expect(row).not.toContainText(/exigibles/i)
  }
  for (const name of ['Indicadores – Áreas', 'Indicadores – Infraestructura', 'Calendario', 'Importar']) {
    await expect(quick(page).getByRole('link', { name: new RegExp(name) })).toBeVisible()
  }
  await expect(page.getByRole('heading', { name: 'Cumplimiento por departamento' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Próximos vencimientos (7 días)' })).toBeVisible()
  await expect(page.getByRole('heading', { name: /^Por revisar/ })).toHaveCount(0)
  await expect(page.getByText('Al día', { exact: true })).toHaveCount(0) // sin semáforo por departamento
})

test('la tarjeta «Atrasadas» abre su tablero filtrado', async ({ pageAs }) => {
  const page = await pageAs('aprobador')
  await page.goto('/')
  await page.getByRole('region', { name: 'Resumen de Áreas' }).getByRole('link', { name: /^Atrasadas en Áreas/ }).click()
  await expect(page).toHaveURL(/\/indicadores\/areas\?condicion=vencida$/)
  await expect(page.getByText('Condición: Vencida')).toBeVisible()
})

test('gerencia: sin Importar', async ({ pageAs }) => {
  const page = await pageAs('gerencia')
  await page.goto('/')
  await expect(quick(page).getByRole('link', { name: /Calendario/ })).toBeVisible()
  await expect(quick(page).getByRole('link', { name: /Importar/ })).toHaveCount(0)
})

test('jefe de RH: solo Áreas y sus acciones', async ({ pageAs }) => {
  const page = await pageAs('jefe')
  await page.goto('/')
  await expect(page.getByRole('region', { name: 'Resumen de Áreas' })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Resumen de Infraestructura' })).toHaveCount(0)
  await expect(quick(page).getByRole('link', { name: /Indicadores – Infraestructura/ })).toHaveCount(0)
})

test('jefe de Infraestructura: solo Infraestructura', async ({ pageAs }) => {
  const page = await pageAs('jefeInf')
  await page.goto('/')
  await expect(page.getByRole('region', { name: 'Resumen de Infraestructura' })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Resumen de Áreas' })).toHaveCount(0)
})

test('responsable: «Mis acciones abiertas» con los chips completos a 390 px', async ({ pageAs }) => {
  const page = await pageAs('responsableSso', { viewport: { width: 390, height: 844 } })
  await page.goto('/')
  await expect(page.getByRole('heading', { name: /^Mis acciones abiertas/ })).toBeVisible()
  // Ningún chip recortado: el texto cabe en su caja
  const clipped = await page.locator('.mantine-Badge-label').evaluateAll((els) =>
    els.filter((el) => el.scrollWidth > el.clientWidth + 1).map((el) => el.textContent),
  )
  expect(clipped).toEqual([])
})

const VIEWPORTS = [
  { name: 'escritorio', width: 1280, height: 900 },
  { name: '390', width: 390, height: 844 },
] as const
const ROLES: Role[] = ['aprobador', 'jefe', 'responsableSso']

for (const vp of VIEWPORTS) {
  test(`capturas del inicio por rol a ${vp.name}`, async ({ pageAs }) => {
    for (const role of ROLES) {
      const page = await pageAs(role, { viewport: vp })
      await page.goto('/')
      await expect(page.getByRole('heading', { level: 1, name: /^Bienvenido/ })).toBeVisible()
      await page.waitForLoadState('networkidle')
      await page.screenshot({ path: path.join(SHOTS_DIR, vp.name, `inicio-${role}.png`), fullPage: true })
    }
  })
}

test('barra superior a 390 px: nombre completo y «Salir» como botón de ícono', async ({ pageAs }) => {
  const page = await pageAs('aprobador', { viewport: { width: 390, height: 844 } })
  await page.goto('/')
  const header = page.locator('header')
  const name = header.getByText('Agroaceite en Acción', { exact: true })
  await expect(name).toBeVisible()
  // sin recortar: el texto cabe en su caja y la barra no desborda
  expect(await name.evaluate((el) => el.scrollWidth <= el.clientWidth + 1)).toBe(true)
  expect(await header.evaluate((el) => el.scrollWidth <= el.clientWidth + 1)).toBe(true)
  const exit = header.getByRole('button', { name: 'Salir' })
  await expect(exit).toBeVisible()
  await exit.click()
  await expect(page).toHaveURL(/\/login/)
})
