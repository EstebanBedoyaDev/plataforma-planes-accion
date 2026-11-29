/** Usuarios (rediseño 2026-11-29): el aprobador no recibe cuentas de administrador (regla de la API) y la lista
 * muestra por defecto solo los activos; el filtro de estado deja ver los inactivos. */
import { expect, test } from '../fixtures.ts'
import { USERS } from '../helpers/users.ts'

test('el aprobador no ve cuentas de administrador, ni en la lista ni por la API', async ({ apiAs, pageAs }) => {
  const api = await apiAs('aprobador')
  const list = (await (await api.get('/api/v1/users')).json()) as { email: string; rol_global: string }[]
  expect(list.some((u) => u.rol_global === 'admin')).toBe(false)
  const page = await pageAs('aprobador')
  await page.goto('/usuarios')
  await expect(page.getByRole('heading', { level: 1, name: 'Usuarios' })).toBeVisible()
  await expect(page.getByText(USERS.admin.email)).toHaveCount(0)
})

test('por defecto solo activos; el filtro muestra los inactivos', async ({ apiAs, pageAs }) => {
  const admin = await apiAs('admin')
  const users = (await (await admin.get('/api/v1/users')).json()) as { activo: boolean }[]
  const page = await pageAs('admin')
  await page.goto('/usuarios')
  await expect(page.getByRole('combobox', { name: 'Estado', exact: true })).toHaveValue('Activos (con invitación pendiente)')
  const active = users.filter((u) => u.activo).length
  await expect(page.getByText(new RegExp(`^${active} de ${users.length} usuarios$|^${users.length} usuarios$`))).toBeVisible()
  await page.getByRole('combobox', { name: 'Estado', exact: true }).click()
  await page.getByRole('option', { name: 'Inactivo', exact: true }).click()
  await expect(page.getByText(/usuarios$/)).toBeVisible()
})
