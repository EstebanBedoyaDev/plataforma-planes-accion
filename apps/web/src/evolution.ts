// Evolución del cumplimiento (decisión del cliente, 2026-12-05; reglas-negocio §4.2). La API calcula las series (fotos
// diarias hasta ayer y hoy en vivo); aquí solo se dan formato y textos. Estado y condición no se aplican a la
// evolución: la API los ignora y los devuelve en `filtros_ignorados` para avisarlo.
import { useQuery } from '@tanstack/react-query'

import { api } from './api'
import { type DashboardFilters, type DashboardKind, filtersQuery } from './dashboard'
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

/** Nombres de las series (leyenda, tooltip y tabla). */
export const SERIES = {
  cumplimiento: 'Cumplimiento a la fecha',
  avance: 'Avance promedio reportado',
  esperado: 'Esperado',
} as const

export type EvolutionRow = {
  fecha: string
  etiqueta: string
  dia_plan: number | null
} & Record<(typeof SERIES)[keyof typeof SERIES], number | null>

const pct = (r: number | null) => (r === null ? null : Math.round(r * 1000) / 10)

export function evolutionRows(points: EvolutionPoint[]): EvolutionRow[] {
  return points.map((p) => ({
    fecha: p.fecha,
    etiqueta: formatDate(p.fecha).slice(0, 5),
    dia_plan: p.dia_plan,
    [SERIES.cumplimiento]: pct(p.cumplimiento),
    [SERIES.avance]: pct(p.avance_reportado),
    [SERIES.esperado]: pct(p.esperado),
  }))
}

export function evolutionTooltipTitle(fecha: string, diaPlan: number | null): string {
  return diaPlan === null ? formatDate(fecha) : `${formatDate(fecha)} · Día ${diaPlan} del plan`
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
