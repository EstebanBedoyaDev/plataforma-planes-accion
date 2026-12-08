/** Administrador con acceso total (decisión del cliente, 2026-12-05; reglas-negocio §2.1): sin membresías ve los
 * planes, su inicio es el del Aprobador y marca cumplida la acción de otro; nunca es responsable posible. */
import { addDays, EVIDENCES, plantToday, unique } from '../env.ts'
import { createAction, expect, planId, responsibleId, test } from '../fixtures.ts'
import { PLANS, USERS } from '../helpers/users.ts'

test('el admin ve los planes y su inicio es el del Aprobador', async ({ apiAs, pageAs }) => {
  const plans = (await (await (await apiAs('admin')).get('/api/v1/plans')).json()) as { titulo: string }[]
  expect(plans.map((p) => p.titulo)).toEqual(expect.arrayContaining(Object.values(PLANS)))

  // Mismas secciones y accesos rápidos (salen de `permisos` de /auth/me)
  const home = async (role: 'admin' | 'aprobador') => {
    const page = await pageAs(role)
    await page.goto('/')
    const quick = page.getByRole('region', { name: 'Accesos rápidos' })
    await expect(quick.getByRole('link').first()).toBeVisible()
    await expect(page.getByRole('region', { name: 'Resumen de Áreas' })).toBeVisible()
    await page.waitForLoadState('networkidle') // sin consultas a medias: «Mis acciones abiertas» sale mientras carga
    return {
      sections: await page.locator('section[aria-label]').evaluateAll((els) => els.map((e) => e.getAttribute('aria-label'))),
      quick: await quick.getByRole('link').allTextContents(),
    }
  }
  expect(await home('admin')).toEqual(await home('aprobador'))
})

test('el admin marca cumplida la acción de otro y nunca es responsable posible', async ({ apiAs, pageAs }) => {
  test.skip(EVIDENCES, 'Con las evidencias encendidas rige el flujo anterior')
  const admin = await apiAs('admin')
  const plan = await planId(admin, PLANS.sso)
  const people = (await (await admin.get(`/api/v1/plans/${plan}/responsables-posibles`)).json()) as { nombre: string }[]
  expect(people.map((p) => p.nombre)).not.toContain(USERS.admin.nombre)

  const text = unique('Acción que cierra el admin')
  const id = await createAction(admin, plan, {
    accion: text,
    responsable_id: await responsibleId(admin, plan, USERS.responsableSso.nombre),
    fecha_limite: addDays(plantToday(), 20),
  })
  const page = await pageAs('admin')
  await page.goto(`/planes/${plan}?accion=${id}`)
  const detail = page.getByRole('dialog', { name: /^Acción n\.º/ })
  await detail.getByRole('button', { name: 'Marcar cumplida', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: 'Marcar cumplida' })
  await dialog.getByRole('button', { name: 'Marcar cumplida', exact: true }).click()
  await expect(dialog).toBeHidden()
  await expect(detail).toContainText('Completada')
})
