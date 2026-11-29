/** Entorno de las pruebas e2e: puertos, rutas y variables de la API. Aislado del de desarrollo (ver
 * infra/docker-compose.e2e.yml): BD planes_e2e en 127.0.0.1:3307 y Mailpit propio en 1026/8026. */
import path from 'node:path'

export const ROOT = path.resolve(import.meta.dirname, '..')
export const API_DIR = path.join(ROOT, 'apps', 'api')
export const TMP_DIR = path.join(ROOT, 'e2e', '.tmp')
export const SHOTS_DIR = path.join(ROOT, 'e2e', 'capturas')
export const PYTHON = process.env.PYTHON || 'python'

export const API_PORT = 8100
export const WEB_URL = 'http://127.0.0.1:4173'
export const API_URL = `http://127.0.0.1:${API_PORT}`
export const MAILPIT_URL = 'http://127.0.0.1:8026'
export const PLANT_TZ = 'America/Guatemala'

function required(name: string): string {
  const value = process.env[name]
  if (!value) throw new Error(`Falta ${name}: corre las pruebas con make e2e (genera los secretos al vuelo)`)
  return value
}

/** Evidencias (flujo anterior): apagadas como en producción (decisión del cliente, 2026-11-28). Para correr la suite
 * del flujo con evidencias: `EVIDENCIAS_HABILITADAS=true make e2e`. */
export const EVIDENCES = process.env.EVIDENCIAS_HABILITADAS === 'true'

export function seedPassword(): string {
  return required('SEED_PASSWORD')
}

/** Variables de la API e2e. Van explícitas (la variable gana sobre apps/api/.env de desarrollo). */
export function apiEnv(): Record<string, string> {
  return {
    ENV: 'development',
    DATABASE_URL: 'mysql+pymysql://planes:planes_e2e@127.0.0.1:3307/planes_e2e?charset=utf8mb4',
    SECRET_KEY: required('SECRET_KEY'),
    SEED_PASSWORD: required('SEED_PASSWORD'),
    PUBLIC_URL: WEB_URL,
    PLANT_TZ,
    STORAGE_DIR: path.join(TMP_DIR, 'storage'),
    SMTP_HOST: '127.0.0.1',
    SMTP_PORT: '1026',
    SMTP_SECURITY: 'none',
    SMTP_USERNAME: '',
    SMTP_PASSWORD: '',
    TRUSTED_PROXIES: '',
    LOGIN_TRUSTED_NETWORKS: '',
    EVIDENCIAS_HABILITADAS: EVIDENCES ? 'true' : 'false',
  }
}

/** Hoy en la planta (AAAA-MM-DD), igual que plant_today() de la API. */
export function plantToday(): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: PLANT_TZ }).format(new Date())
}

export function addDays(iso: string, days: number): string {
  const d = new Date(`${iso}T00:00:00Z`)
  d.setUTCDate(d.getUTCDate() + days)
  return d.toISOString().slice(0, 10)
}

/** Sufijo único por ejecución: cada escenario crea sus propios datos y no depende de otros. */
export function unique(prefix: string): string {
  return `${prefix} E2E-${Date.now().toString(36)}${Math.floor(Math.random() * 1e4)}`
}
