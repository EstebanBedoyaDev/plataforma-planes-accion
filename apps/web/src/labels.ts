// Etiquetas legibles en español para los códigos internos de la API. Nunca mostrar el código al usuario.
import type { DeptRole, GlobalRole } from './auth'

export const GLOBAL_ROLE_LABEL: Record<GlobalRole, string> = {
  admin: 'Administrador',
  coordinador_planta: 'Coordinador de planta',
  gerencia: 'Gerencia',
  usuario: 'Usuario',
}

export const DEPT_ROLE_LABEL: Record<DeptRole, string> = {
  jefe: 'Jefe de departamento',
  responsable: 'Responsable',
  consulta: 'Consulta',
}

export const PLAN_STATUS_LABEL: Record<string, string> = {
  borrador: 'Borrador',
  activo: 'Activo',
  cerrado: 'Cerrado',
}

export const ACTION_STATUS_LABEL: Record<string, string> = {
  pendiente: 'Pendiente',
  en_progreso: 'En progreso',
  en_revision: 'En revisión',
  completada: 'Completada',
  cancelada: 'Cancelada',
}

/** Para códigos que la UI no conoce (p. ej. un rol nuevo en la API): legible, sin guiones bajos. */
export function labelOf(map: Record<string, string>, code: string): string {
  return map[code] ?? code.replaceAll('_', ' ')
}

export interface UserStatusInfo {
  label: string
  color: string
}

export function userStatus(u: { activo: boolean; invitacion_pendiente: boolean }): UserStatusInfo {
  if (!u.activo) return { label: 'Inactivo', color: 'gray' }
  if (u.invitacion_pendiente) return { label: 'Invitación pendiente', color: 'yellow' }
  return { label: 'Activo', color: 'verde' }
}
