/** Comandos de Python de la API (job de avisos, archivo de importación) con el mismo entorno que la API e2e. */
import { execFile } from 'node:child_process'
import { promisify } from 'node:util'

import { API_DIR, apiEnv, PYTHON } from '../env.ts'

const run = promisify(execFile)

export async function python(args: string[]): Promise<string> {
  const { stdout } = await run(PYTHON, args, {
    cwd: API_DIR,
    env: { ...process.env, ...apiEnv() },
    timeout: 120_000,
  })
  return stdout
}

/** Job de avisos con día simulado (opciones solo de desarrollo; la API e2e corre con ENV=development). */
export function runAlertsJob(fecha: string): Promise<string> {
  return python(['-m', 'app.cli.alerts', '--fecha', fecha, '--ignorar-hora'])
}
