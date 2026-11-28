/** Importador desde la pantalla (reglas de dominio 5): plantilla oficial llena con datos ficticios → vista previa →
 * emparejar responsable → confirmación → el plan creado muestra sus acciones. */
import path from 'node:path'

import { addDays, plantToday, TMP_DIR, unique } from '../env.ts'
import { expect, pick, test } from '../fixtures.ts'
import { python } from '../helpers/python.ts'
import { USERS } from '../helpers/users.ts'

test('importar la plantilla oficial: vista previa, confirmación y plan creado', async ({ pageAs }) => {
  const stamp = unique('').trim()
  const file = path.join(TMP_DIR, `plantilla-${Date.now()}.xlsx`)
  const alias = `Persona ficticia ${stamp}` // nombre nuevo: siempre pide emparejar
  const today = plantToday()
  await python([path.join(import.meta.dirname, '..', 'helpers', 'make_template.py'), file, stamp, today, alias])
  const title = unique('Plan importado')

  const page = await pageAs('aprobador')
  await page.goto('/importar')
  const main = page.getByRole('main')
  await pick(main, /^Departamento de destino/, 'CAL · Calidad')
  await main.locator('input[type=file]').setInputFiles(file)
  await main.getByRole('button', { name: 'Ver vista previa' }).click()

  await expect(main.getByText('Responsables sin emparejar')).toBeVisible()
  await pick(main, new RegExp(`^«${alias}»`), USERS.responsableCal.nombre)
  await main.getByLabel(/^Fecha de finalización del plan/).fill(addDays(today, 120))
  await main.getByRole('button', { name: 'Continuar' }).click()

  await main.getByLabel(/^Título del plan/).fill(title)
  await main.getByRole('radio', { name: 'Activo' }).check()
  await main.getByRole('button', { name: 'Importar y abrir el plan' }).click()

  await expect(page).toHaveURL(/\/planes\/\d+/)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(title)
  for (const n of ['uno', 'dos', 'tres']) {
    await expect(page.getByRole('button', { name: `Accion importada ${n} ${stamp}` })).toBeVisible()
  }
})
