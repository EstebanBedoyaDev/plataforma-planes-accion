import { keepPreviousData, useQuery } from '@tanstack/react-query'

import { api } from './api'
import type { CalendarResponse } from './calendarEvents'

export interface CalendarQuery {
  /** Sin rango, la API responde el mes de hoy en la planta. */
  range: { desde: string; hasta: string } | null
  departamentoId: number | null
  soloMias: boolean
}

/** Bajo la clave 'actions': se refresca con cualquier cambio de planes o acciones (`useInvalidate`). */
export function useCalendar(q: CalendarQuery, enabled = true) {
  const qs = new URLSearchParams()
  if (q.range) {
    qs.set('desde', q.range.desde)
    qs.set('hasta', q.range.hasta)
  }
  if (q.departamentoId) qs.set('departamento_id', String(q.departamentoId))
  if (q.soloMias) qs.set('solo_mias', 'true')
  const query = qs.toString()
  return useQuery({
    queryKey: ['actions', 'calendario', q],
    queryFn: () => api<CalendarResponse>(`/api/v1/calendario${query ? `?${query}` : ''}`),
    placeholderData: keepPreviousData,
    enabled,
  })
}
