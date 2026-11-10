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

export const FINDING_TYPE_LABEL: Record<string, string> = {
  nc_mayor: 'NC mayor',
  nc_menor: 'NC menor',
  observacion: 'Observación',
  nc_interna: 'NC interna',
  mejora: 'Mejora',
}

export const PRIORITY_LABEL: Record<string, string> = {
  alta: 'Alta',
  media: 'Media',
  baja: 'Baja',
}

/** Color del estado (no de la condición: vencida, por vencer… llegan en el sprint 2). */
export const ACTION_STATUS_COLOR: Record<string, string> = {
  pendiente: 'gray',
  en_progreso: 'blue',
  en_revision: 'yellow',
  completada: 'verde',
  cancelada: 'dark',
}

export const PLAN_STATUS_COLOR: Record<string, string> = {
  borrador: 'gray',
  activo: 'verde',
  cerrado: 'dark',
}

/** Nombre del botón de un cambio de estado de la acción. Cuáles se ofrecen lo decide la API. */
export function transitionLabel(from: string, to: string): string {
  if (to === 'cancelada') return 'Cancelar acción'
  if (to === 'completada') return 'Aprobar'
  if (to === 'en_revision') return 'Enviar a revisión'
  if (from === 'en_revision' && to === 'en_progreso') return 'Rechazar'
  if (from === 'completada' && to === 'en_progreso') return 'Reabrir'
  if (from === 'cancelada' && to === 'pendiente') return 'Reactivar'
  if (from === 'pendiente' && to === 'en_progreso') return 'Iniciar'
  if (from === 'en_progreso' && to === 'pendiente') return 'Volver a pendiente'
  return labelOf(ACTION_STATUS_LABEL, to)
}

/** Botones de transición que son de riesgo (rojo). */
export function isDestructiveTransition(from: string, to: string): boolean {
  return to === 'cancelada' || (from === 'en_revision' && to === 'en_progreso')
}

export function planTransitionLabel(from: string, to: string): string {
  if (to === 'cerrado') return 'Cerrar plan'
  if (from === 'cerrado' && to === 'activo') return 'Reabrir plan'
  if (to === 'activo') return 'Activar plan'
  return labelOf(PLAN_STATUS_LABEL, to)
}

/** Fecha ISO (AAAA-MM-DD) en formato local dd/mm/aaaa, sin pasar por `Date` (evita corrimientos de zona). */
export function formatDate(iso: string | null): string {
  if (!iso) return '—'
  const [y, m, d] = iso.split('-')
  return `${d}/${m}/${y}`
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
