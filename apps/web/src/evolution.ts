// Evolución del cumplimiento (decisión del cliente, 2026-12-05; barras semanales desde la fase 11; reglas-negocio
// §4.2). La API calcula las series diarias (fotos hasta ayer y hoy en vivo); aquí se agrupan por semana y se dan
// formato y textos. Estado y condición no se aplican a la
// evolución: la API los ignora y los devuelve en `filtros_ignorados` para avisarlo.
import { useQuery } from '@tanstack/react-query'

import { api } from './api'
import { type DashboardFilters, type DashboardKind, filtersQuery } from './dashboard'
import { mondayOf, toDay, toIso } from './dates'
import { formatDate } from './labels'

export interface EvolutionPoint {
  fecha: string
  dia_plan: number | null
  total: number
  cumplimiento: number | null
  avance_reportado: number | null
  esperado: number | null
}

export interface Evolution {
  hoy_planta: string
  inicio_plan: string | null
  desde: string
  completa: boolean
  filtros_ignorados: string[]
  puntos: EvolutionPoint[]
}

const pct = (r: number | null) => (r === null ? null : Math.round(r * 1000) / 10)
const dm = (iso: string) => formatDate(iso).slice(0, 5)

/** «Cumplimiento semana a semana» (fase 11, §4.2): una barra por semana de lunes a domingo (fechas de la planta). */
export interface WeekBar {
  /** Lunes y domingo de la semana (AAAA-MM-DD). */
  lunes: string
  domingo: string
  /** Eje: «dd/mm» del lunes. */
  etiqueta: string
  /** Cumplimiento a la fecha al cierre de la semana (la de hoy, con el valor de hoy), en % con un decimal. */
  cumplimiento: number | null
  /** Diferencia en puntos con la semana anterior (null en la primera, si falta esa semana o alguna no tiene base). */
  delta: number | null
  /** La semana de hoy: su valor es el de hoy, todavía puede cambiar. */
  enCurso: boolean
}

/**
 * Agrupa la serie diaria por semana (lunes a domingo, sin zona del navegador): cada semana cerrada toma el
 * cumplimiento de su último día con dato (null solo si ninguno tiene base); la de `hoy` usa el valor de hoy (el último
 * punto de la serie) y va «en curso». La API no cambia.
 */
export function weeklyBars(points: EvolutionPoint[], hoy: string): WeekBar[] {
  const thisWeek = mondayOf(toDay(hoy))
  const byWeek = new Map<number, EvolutionPoint>()
  for (const p of [...points].sort((a, b) => a.fecha.localeCompare(b.fecha))) {
    const monday = mondayOf(toDay(p.fecha))
    // semanas cerradas: el último día con dato (un domingo sin base no borra el viernes); la de hoy, el valor de hoy
    if (monday === thisWeek || p.cumplimiento !== null || !byWeek.has(monday)) byWeek.set(monday, p)
  }
  const bars: WeekBar[] = []
  let prev: { monday: number; value: number | null } | null = null
  for (const [monday, p] of [...byWeek.entries()].sort((a, b) => a[0] - b[0])) {
    const value = pct(p.cumplimiento)
    const consecutive = prev !== null && prev.monday === monday - 7
    bars.push({
      lunes: toIso(monday),
      domingo: toIso(monday + 6),
      etiqueta: dm(toIso(monday)),
      cumplimiento: value,
      delta:
        consecutive && value !== null && prev!.value !== null ? Math.round((value - prev!.value) * 10) / 10 : null,
      enCurso: monday === thisWeek,
    })
    prev = { monday, value }
  }
  return bars
}

/** Últimas `max` semanas para el gráfico (la tabla lista todas). */
export const MAX_WEEKS = 26

/** «+3,2 pts» / «−1,5 pts» / «sin cambio» respecto de la semana anterior; null si no hay con qué comparar. */
export function formatDelta(delta: number | null): string | null {
  if (delta === null) return null
  if (delta === 0) return 'sin cambio'
  const n = Math.abs(delta).toLocaleString('es', { maximumFractionDigits: 1 })
  return `${delta > 0 ? '+' : '−'}${n} pts`
}

/** Título del tooltip y de la fila de la tabla: «Semana del 30/11 al 06/12 (en curso)». */
export function weekTitle(b: WeekBar): string {
  return `Semana del ${dm(b.lunes)} al ${dm(b.domingo)}${b.enCurso ? ' (en curso)' : ''}`
}

/** Más de un punto: hay días anteriores a hoy. */
export function hasHistory(points: EvolutionPoint[]): boolean {
  return points.length > 1
}

const IGNORED_LABEL: Record<string, string> = { estado: 'estado', condicion: 'condición' }

const INCOMPLETE =
  'Algunas acciones no tienen historia anterior: la evolución empieza el primer día con datos de todas.'

/** Nota bajo el título: filtros que no se aplican y, si la hay, historia incompleta (ambas cosas a la vez). */
export function evolutionNote(ignored: string[], complete: boolean): string | null {
  const names = ignored.map((k) => IGNORED_LABEL[k] ?? k)
  const parts: string[] = []
  if (names.length === 1) parts.push(`El filtro de ${names[0]} no se aplica a la evolución.`)
  if (names.length > 1) parts.push(`Los filtros de ${names.join(' y ')} no se aplican a la evolución.`)
  if (!complete) parts.push(INCOMPLETE)
  return parts.length ? parts.join(' ') : null
}

export function usePlanEvolution(planId: number, filters: DashboardFilters) {
  return useQuery({
    queryKey: ['plan', planId, 'tablero', 'evolucion', filters],
    queryFn: () => api<Evolution>(`/api/v1/plans/${planId}/tablero/evolucion${filtersQuery(filters)}`),
    placeholderData: (prev) => prev,
  })
}

export function useScopeEvolution(filters: DashboardFilters, enabled: boolean, tipo?: DashboardKind) {
  const extra: Record<string, string> = tipo ? { tipo } : {}
  return useQuery({
    queryKey: ['indicadores', 'tablero', 'evolucion', tipo ?? null, filters],
    queryFn: () => api<Evolution>(`/api/v1/tablero/evolucion${filtersQuery(filters, extra)}`),
    placeholderData: (prev) => prev,
    enabled,
  })
}
