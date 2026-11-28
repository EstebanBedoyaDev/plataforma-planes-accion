/** Usuarios ficticios del seed (apps/api/app/cli/seed.py) por rol. La contraseña sale de SEED_PASSWORD. */
export const USERS = {
  aprobador: { email: 'coordinacion.titular@example.com', nombre: 'Coordinación titular (prueba)' },
  suplente: { email: 'coordinacion.suplente@example.com', nombre: 'Coordinación suplente (prueba)' },
  gerencia: { email: 'gerencia@example.com', nombre: 'Gerencia (prueba)' },
  jefe: { email: 'jefe.rh@example.com', nombre: 'Jefatura RH (prueba)' },
  jefeInf: { email: 'jefe.inf@example.com', nombre: 'Jefatura INF (prueba)' },
  responsable: { email: 'responsable1.rh@example.com', nombre: 'Responsable 1 RH (prueba)' },
  responsableSso: { email: 'responsable2.sso@example.com', nombre: 'Responsable 2 SSO (prueba)' },
  responsableCal: { email: 'responsable1.cal@example.com', nombre: 'Responsable 1 CAL (prueba)' },
  consulta: { email: 'consulta.rh@example.com', nombre: 'Consulta RH (prueba)' },
  admin: { email: 'admin@example.com', nombre: 'Administración (prueba)' },
} as const

export type Role = keyof typeof USERS

/** Planes ficticios del seed. */
export const PLANS = {
  rh: 'Plan de acción RH (prueba)',
  sso: 'Plan de acción SSO (prueba)',
  cal: 'Plan de acción CAL (prueba)',
  inf: 'Plan de infraestructura de fincas (prueba)',
} as const
