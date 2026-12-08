// Alerta «Los correos no están saliendo» (decisión del cliente, 2026-12-08; reglas-negocio §5.4). La API decide si hay
// alerta (pendientes de más de 2 h o envío detenido) y a quién se le muestra (`permisos.ver_estado_correos`).
import { useQuery } from '@tanstack/react-query'

import { api } from './api'

export interface MailHealth {
  alerta: boolean
  /** Fecha y hora de la planta del pendiente más antiguo, "AAAA-MM-DDTHH:MM" (sin zona: ya viene en hora local). */
  desde: string | null
  pendientes: number
}

/** Cada 5 minutos, solo con la pestaña visible (como la campana). */
export const MAIL_HEALTH_POLL_MS = 5 * 60_000

export function useMailHealth(enabled: boolean) {
  return useQuery({
    queryKey: ['estado-correos'],
    queryFn: () => api<MailHealth>('/api/v1/estado-correos'),
    enabled,
    refetchInterval: MAIL_HEALTH_POLL_MS,
    refetchIntervalInBackground: false,
  })
}

/** «Los correos no están saliendo desde dd/mm/aaaa hh:mm: N pendientes», o null sin alerta. Sin conversiones de zona:
 * la fecha llega en hora de la planta. */
export function mailAlertText(h: MailHealth | undefined): string | null {
  if (!h?.alerta || !h.desde) return null
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(h.desde)
  if (!m) return null
  const [, y, mo, d, hh, mm] = m
  const n = h.pendientes
  return `Los correos no están saliendo desde ${d}/${mo}/${y} ${hh}:${mm}: ${n} ${n === 1 ? 'pendiente' : 'pendientes'}`
}
