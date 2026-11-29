// Inicio (rediseño pedido por el cliente, 2026-11-29). Solo da forma a lo que entrega la API para el alcance del
// usuario (planta o sus departamentos): no decide permisos ni calcula condiciones.
import type { CalendarEntry } from './calendarEvents'
import type { DashboardFilters } from './dashboard'
import { toDay, toIso, weekday } from './dates'
import { MONTHS } from './labels'

export interface EntryCard {
  key: string
  label: string
  value: number
  /** Filtro de la vista a la que enlaza (tablero de su tipo). */
  filter: DashboardFilters
  /** Color con significado del número (atrasadas); el resto, el texto normal. */
  color?: string
}

interface SummaryLike {
  por_estado: Record<string, number>
  por_condicion: Record<string, number>
  indicadores: { total: number }
  /** Conteo agrupado que calcula la API (en progreso + en revisión). */
  en_proceso: number
}

/** N.º de actividades (sin canceladas) · Completadas · En proceso (en progreso + en revisión) · Sin empezar ·
 * Atrasadas (condición vencida). */
export function entryCards(s: SummaryLike): EntryCard[] {
  const st = (k: string) => s.por_estado[k] ?? 0
  return [
    { key: 'total', label: 'N.º de actividades', value: s.indicadores.total, filter: {} },
    { key: 'completadas', label: 'Completadas', value: st('completada'), filter: { estado: 'completada' } },
    {
      key: 'en_proceso',
      label: 'En proceso',
      value: s.en_proceso,
      filter: { estado: 'en_proceso' },
    },
    { key: 'sin_empezar', label: 'Sin empezar', value: st('pendiente'), filter: { estado: 'pendiente' } },
    {
      key: 'atrasadas',
      label: 'Atrasadas',
      value: s.por_condicion.vencida ?? 0,
      filter: { condicion: 'vencida' },
      color: 'red.8',
    },
  ]
}

export const UPCOMING_DAYS = 7
export const UPCOMING_MAX = 10

/** Acciones abiertas que vencen de hoy a hoy + 7 días (de la planta), por fecha; como máximo 10. */
export function upcomingDue(entries: CalendarEntry[], hoy: string, days = UPCOMING_DAYS, max = UPCOMING_MAX) {
  const from = toDay(hoy)
  const to = from + days
  return entries
    .filter((e) => e.estado !== 'completada' && e.estado !== 'cancelada')
    .filter((e) => toDay(e.fecha_limite) >= from && toDay(e.fecha_limite) <= to)
    .sort((a, b) => a.fecha_limite.localeCompare(b.fecha_limite) || a.plan_id - b.plan_id || a.seq - b.seq)
    .slice(0, max)
}

/** Rango de la consulta del calendario para los próximos vencimientos. */
export function upcomingRange(hoy: string, days = UPCOMING_DAYS): { desde: string; hasta: string } {
  return { desde: hoy, hasta: toIso(toDay(hoy) + days) }
}

const WEEKDAYS = ['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo']

/** «Hoy, sábado 28 de noviembre de 2026» (hoy de la planta, de la API; sin `Date` local). */
export function formatToday(hoy: string): string {
  const [y, m, d] = hoy.split('-').map(Number)
  return `Hoy, ${WEEKDAYS[weekday(toDay(hoy))]} ${d} de ${MONTHS[m - 1]} de ${y}`
}
