/** Alerta «Los correos no están saliendo» (decisión del cliente, 2026-12-08; reglas-negocio §5.4): con un aviso
 * pendiente desde hace más de 2 horas, el Aprobador la ve en la app (escritorio y 390 px); un responsable no. */
import path from 'node:path'

import { SHOTS_DIR } from '../env.ts'
import { expect, test } from '../fixtures.ts'
import { python } from '../helpers/python.ts'

const backlog = (cmd: 'crear' | 'borrar') =>
  python([path.join(import.meta.dirname, '..', 'helpers', 'mail_backlog.py'), cmd])

const ALERT = /Los correos no están saliendo desde \d{2}\/\d{2}\/\d{4} \d{2}:\d{2}: \d+ pendientes?/

test.afterEach(async () => {
  await backlog('borrar')
})

test('el Aprobador ve la alerta de correos detenidos; el responsable no', async ({ pageAs }) => {
  await backlog('crear')
  for (const vp of [
    { name: 'escritorio', width: 1280, height: 900 },
    { name: '390', width: 390, height: 844 },
  ]) {
    const page = await pageAs('aprobador', { viewport: { width: vp.width, height: vp.height } })
    await expect(page.getByRole('alert').filter({ hasText: ALERT })).toBeVisible()
    await page.screenshot({ path: path.join(SHOTS_DIR, `alerta-correos-${vp.name}.png`), fullPage: true })
  }
  const resp = await pageAs('responsable')
  await expect(resp.getByRole('heading', { level: 1 })).toBeVisible()
  await expect(resp.getByText(/Los correos no están saliendo/)).toHaveCount(0)
})
