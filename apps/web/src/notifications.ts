// Campana de avisos (reglas-negocio §5.5). Sin reglas de permisos: la API decide qué ve cada uno (`disponible`).
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api } from './api'
import { formatDate, labelOf, NOTIFICATION_KIND_LABEL } from './labels'

export interface NotificationItem {
  id: number
  tipo: string
  creado: string // ISO en UTC
  leido: boolean
  disponible: boolean
  enlace: string
  plan_id: number | null
  accion_id: number | null
  departamento: string | null
  plan_titulo: string | null
  seq: number | null
  fecha_limite: string | null
  texto_accion: string | null
  cantidad: number | null
}

export interface Bell {
  no_leidas: number
  avisos: NotificationItem[]
}

const KEY = ['notificaciones'] as const
/** Consulta periódica del contador: TanStack la pausa con la pestaña oculta (sin websockets). */
export const POLL_MS = 60_000
const SUMMARY_KINDS = new Set(['resumen_departamento', 'resumen_planta'])
/** Avisos de un plan con varias acciones: cuántas, sin el texto de ninguna. */
const PLAN_KINDS = new Set(['asignadas_plan', 'fechas_cambiadas'])
/** Contratistas (§11.8): solo conteos y enlaces, sin nombres. */
const CONTRACTOR_KINDS = new Set([
  'contratistas_por_revisar',
  'contratista_rechazado',
  'contrato_por_vencer',
  'contrato_vence_hoy',
  'documento_por_vencer',
])

export function useUnreadCount() {
  return useQuery({
    queryKey: [...KEY, 'no-leidas'],
    queryFn: () => api<{ no_leidas: number }>('/api/v1/notificaciones/no-leidas'),
    refetchInterval: POLL_MS,
    refetchIntervalInBackground: false,
    select: (r) => r.no_leidas,
  })
}

export function useBell(enabled: boolean) {
  return useQuery({
    queryKey: [...KEY, 'lista'],
    queryFn: () => api<Bell>('/api/v1/notificaciones?limite=20'),
    enabled,
  })
}

function useInvalidateBell() {
  const qc = useQueryClient()
  return () => void qc.invalidateQueries({ queryKey: KEY })
}

export function useMarkRead() {
  const invalidate = useInvalidateBell()
  return useMutation({
    mutationFn: (id: number) => api<void>(`/api/v1/notificaciones/${id}/leido`, { method: 'POST' }),
    onSuccess: invalidate,
  })
}

export function useMarkAllRead() {
  const invalidate = useInvalidateBell()
  return useMutation({
    mutationFn: () => api<{ no_leidas: number }>('/api/v1/notificaciones/leer-todos', { method: 'POST' }),
    onSuccess: invalidate,
  })
}

// ---------- textos (puros, con tests) ----------

export const UNAVAILABLE = 'Acción no disponible'

export function badgeText(n: number): string {
  return n > 99 ? '99+' : String(n)
}

export function notificationTitle(item: Pick<NotificationItem, 'tipo'>): string {
  return labelOf(NOTIFICATION_KIND_LABEL, item.tipo)
}

/** Segunda línea: dónde y qué. Sin acceso, nada del plan ni de la acción. */
export function notificationContext(item: NotificationItem): string {
  if (SUMMARY_KINDS.has(item.tipo)) return 'Ver indicadores'
  if (item.tipo === 'contratistas_por_revisar') {
    const n = item.cantidad ?? 0
    return `${n} ${n === 1 ? 'documento' : 'documentos'} por revisar`
  }
  if (item.tipo === 'contratista_rechazado') return 'Hay que pedirlo de nuevo al contratista'
  if (item.tipo === 'contrato_vence_hoy') return 'Hoy vence: pide la renovación'
  if (item.tipo === 'contrato_por_vencer' || item.tipo === 'documento_por_vencer')
    return item.fecha_limite ? `Vence el ${formatDate(item.fecha_limite)}: pide la renovación` : 'Pide la renovación'
  if (!item.disponible) return UNAVAILABLE
  const where = [item.departamento, item.plan_titulo].filter(Boolean).join(' · ')
  if (PLAN_KINDS.has(item.tipo)) {
    const n = item.cantidad ?? 0
    const parts = [where, `${n} ${n === 1 ? 'acción' : 'acciones'}`]
    if (item.tipo === 'fechas_cambiadas' && item.fecha_limite) parts.push(`nueva fecha ${formatDate(item.fecha_limite)}`)
    return parts.filter(Boolean).join(' · ')
  }
  const parts = [where, item.seq !== null ? `N.º ${item.seq}` : null]
  if (item.fecha_limite) parts.push(`vence ${formatDate(item.fecha_limite)}`)
  return parts.filter(Boolean).join(' · ')
}

/** Texto de la acción (solo si la API lo entrega: el usuario todavía la ve). */
export function notificationText(item: NotificationItem): string | null {
  if (SUMMARY_KINDS.has(item.tipo) || PLAN_KINDS.has(item.tipo) || CONTRACTOR_KINDS.has(item.tipo)) return null
  return item.disponible ? item.texto_accion : UNAVAILABLE
}

/** "hace 5 min", "hace 3 h", "hace 2 días" a partir de una marca UTC; `nowMs` inyectado. */
export function timeAgo(iso: string, nowMs: number): string {
  const minutes = Math.max(0, Math.floor((nowMs - Date.parse(iso)) / 60_000))
  if (minutes < 1) return 'ahora'
  if (minutes < 60) return `hace ${minutes} min`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `hace ${hours} h`
  const days = Math.floor(hours / 24)
  return `hace ${days} ${days === 1 ? 'día' : 'días'}`
}
