/** Contraseñas (reglas-negocio §8): cambiar la propia desde Mi cuenta y restablecer la de otra persona desde
 * Usuarios. Cada escenario crea su propio usuario ficticio por la API (alta + invitación aceptada): nunca se toca un
 * usuario del seed, porque el resto de la suite entra con SEED_PASSWORD. */
import { type APIRequestContext, request } from '@playwright/test'

import { unique, WEB_URL } from '../env.ts'
import { expect, loginWith, test } from '../fixtures.ts'

interface Person {
  email: string
  nombre: string
}

/** Alta por API como `api` (admin o aprobador): responsable de RH, ya con contraseña. */
async function newPerson(api: APIRequestContext, password: string): Promise<Person> {
  const id = unique('').trim().toLowerCase()
  const person = { email: `${id}@example.com`, nombre: `Persona ${id} (prueba)` }
  const depts = (await (await api.get('/api/v1/departments')).json()) as { id: number; codigo: string }[]
  const rh = depts.find((d) => d.codigo === 'RH')!
  const created = await api.post('/api/v1/users', {
    data: { ...person, rol_global: 'usuario', departamentos: [{ departamento_id: rh.id, rol: 'responsable' }] },
  })
  expect(created.status(), await created.text()).toBe(201)
  const token = ((await created.json()) as { enlace_invitacion: string }).enlace_invitacion.split('#')[1]
  const accepted = await api.post('/api/v1/invitations/accept', { data: { token, password } })
  expect(accepted.status()).toBe(204)
  return person
}

/** Sesión por API (otro "dispositivo") de esa persona. */
async function sessionOf(email: string, password: string): Promise<APIRequestContext> {
  const ctx = await request.newContext({ baseURL: WEB_URL })
  const r = await ctx.post('/api/v1/auth/login', { data: { email, password } })
  expect(r.status()).toBe(200)
  return ctx
}

async function loginStatus(email: string, password: string): Promise<number> {
  const ctx = await request.newContext({ baseURL: WEB_URL })
  const status = (await ctx.post('/api/v1/auth/login', { data: { email, password } })).status()
  await ctx.dispose()
  return status
}

test('cambiar mi contraseña: sigue esta sesión y se cierran las demás', async ({ apiAs, page }) => {
  const OLD = 'contraseña-inicial-e2e-1'
  const NEW = 'contraseña-cambiada-e2e-2'
  const person = await newPerson(await apiAs('admin'), OLD)
  const otherDevice = await sessionOf(person.email, OLD)

  await loginWith(page, person.email, OLD)
  await page.getByRole('navigation', { name: 'Menú principal' }).getByRole('link', { name: 'Mi cuenta' }).click()
  await expect(page.getByRole('heading', { name: 'Mi cuenta' })).toBeVisible()
  await page.getByLabel(/^Contraseña actual/).first().fill(OLD)
  await page.getByLabel(/^Nueva contraseña/).first().fill(NEW)
  await page.getByLabel(/^Repite la nueva contraseña/).first().fill(NEW)
  await page.getByRole('button', { name: 'Cambiar contraseña' }).click()
  await expect(page.getByRole('status')).toContainText('Contraseña cambiada')

  await page.reload() // esta sesión sigue
  await expect(page.getByRole('heading', { name: 'Mi cuenta' })).toBeVisible()
  expect((await otherDevice.get('/api/v1/auth/me')).status()).toBe(401) // el otro dispositivo, fuera
  await otherDevice.dispose()
  expect(await loginStatus(person.email, OLD)).toBe(401)
  expect(await loginStatus(person.email, NEW)).toBe(200)
})

test('cambiar mi contraseña: con la actual incorrecta no cambia nada', async ({ apiAs, page }) => {
  const OLD = 'contraseña-inicial-e2e-3'
  const person = await newPerson(await apiAs('admin'), OLD)
  await loginWith(page, person.email, OLD)
  await page.goto('/mi-cuenta')
  await page.getByLabel(/^Contraseña actual/).first().fill('no-es-la-actual-e2e')
  await page.getByLabel(/^Nueva contraseña/).first().fill('otra-contraseña-e2e-4')
  await page.getByLabel(/^Repite la nueva contraseña/).first().fill('otra-contraseña-e2e-4')
  await page.getByRole('button', { name: 'Cambiar contraseña' }).click()
  await expect(page.getByRole('alert')).toContainText('La contraseña actual no es correcta')
  expect(await loginStatus(person.email, OLD)).toBe(200)
})

test('restablecer la contraseña desde Usuarios: cierra sus sesiones y el enlace nuevo funciona', async ({
  apiAs,
  pageAs,
  page,
}) => {
  const OLD = 'contraseña-olvidada-e2e-5'
  const NEW = 'contraseña-recuperada-e2e-6'
  const person = await newPerson(await apiAs('admin'), OLD)
  const theirSession = await sessionOf(person.email, OLD)

  const approver = await pageAs('aprobador')
  await approver.goto('/usuarios')
  await approver.getByLabel('Buscar').fill(person.email)
  const row = approver.getByRole('row').filter({ hasText: person.email })
  await row.getByRole('button', { name: 'Restablecer contraseña' }).click()
  const dialog = approver.getByRole('dialog', { name: 'Restablecer contraseña' })
  const confirm = dialog.getByRole('button', { name: 'Restablecer contraseña' })
  await expect(confirm).toBeDisabled() // el motivo es obligatorio
  await dialog.getByLabel(/^Motivo/).fill('Olvidó su contraseña (prueba e2e)')
  await confirm.click()
  const link = await dialog.getByLabel('Enlace de invitación').inputValue()
  expect(link).toContain('/invitacion#')

  expect((await theirSession.get('/api/v1/auth/me')).status()).toBe(401) // sesiones cerradas
  await theirSession.dispose()
  expect(await loginStatus(person.email, OLD)).toBe(401) // la contraseña vieja ya no sirve

  await page.goto(link) // mismo flujo que una invitación
  await page.getByLabel(/^Contraseña nueva/).first().fill(NEW)
  await page.getByLabel(/^Repite la contraseña/).first().fill(NEW)
  await page.getByRole('button', { name: 'Crear contraseña' }).click()
  await expect(page).toHaveURL(/\/login/)
  await loginWith(page, person.email, NEW)
})
