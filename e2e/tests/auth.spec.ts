/** Login con cada rol: el menú muestra solo lo suyo (sale de `permisos` de /auth/me, calculados con
 * permissions.py). Credenciales inválidas: rechazo sin entrar. */
import { expect, login, test } from '../fixtures.ts'
import type { Role } from '../helpers/users.ts'

// Los tableros salen según el tipo de departamento que cada uno ve (permisos de /auth/me)
const BOTH = ['Indicadores – Áreas', 'Indicadores – Infraestructura']
const RH_READER = ['Inicio', 'Gestión de actividades', 'Indicadores – Áreas', 'Calendario', 'Mi cuenta']
const MENUS: [Role, string, string[]][] = [
  [
    'aprobador',
    'Aprobador',
    ['Inicio', 'Gestión de actividades', ...BOTH, 'Calendario', 'Importar', 'Contratistas', 'Usuarios', 'Mi cuenta'],
  ],
  ['gerencia', 'Gerencia', ['Inicio', 'Gestión de actividades', ...BOTH, 'Calendario', 'Mi cuenta']],
  ['jefe', 'Jefe de departamento', RH_READER],
  ['jefeInf', 'Jefe de Infraestructura', ['Inicio', 'Gestión de actividades', BOTH[1], 'Calendario', 'Mi cuenta']],
  ['responsable', 'Responsable', RH_READER],
  ['consulta', 'Consulta', RH_READER],
  // Acceso total (decisión del cliente, 2026-12-05): lo del Aprobador más Departamentos
  [
    'admin',
    'Administrador',
    [
      'Inicio',
      'Gestión de actividades',
      ...BOTH,
      'Calendario',
      'Importar',
      'Contratistas',
      'Departamentos',
      'Usuarios',
      'Mi cuenta',
    ],
  ],
  // Contratistas (fase 10) y, como responsable de los compromisos (§11.10), su plan y su calendario
  ['gestora', 'Gestora de contratistas', ['Inicio', 'Gestión de actividades', 'Calendario', 'Contratistas', 'Mi cuenta']],
]

for (const [role, label, items] of MENUS) {
  test(`login de ${label}: el menú muestra solo lo suyo`, async ({ page }) => {
    await login(page, role)
    const menu = page.getByRole('navigation', { name: 'Menú principal' })
    await expect(menu.getByRole('link')).toHaveText(items)
    await page.getByRole('button', { name: 'Salir' }).click()
    await expect(page).toHaveURL(/\/login/)
  })
}

test('credenciales inválidas: se rechazan y no entra', async ({ page }) => {
  await page.goto('/login')
  await page.getByLabel('Correo').fill('no.existe@example.com')
  await page.getByLabel('Contraseña').first().fill('contraseña-que-no-es-0000')
  await page.getByRole('button', { name: 'Ingresar' }).click()
  await expect(page.getByRole('alert')).toBeVisible()
  await expect(page).toHaveURL(/\/login/)
  await page.goto('/')
  await expect(page).toHaveURL(/\/login/)
})
