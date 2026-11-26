// Tableros (fase 8, reglas-negocio §4.1). La API calcula todo (agregados, condición, conteo regresivo y si es
// urgente) con "hoy" de la planta; aquí solo se da forma a los datos para los gráficos y se arma la consulta.
import { useQuery } from '@tanstack/react-query'

import { api } from './api'
import { CONDITION_COLOR, CONDITION_LABEL, formatDate, labelOf, PRIORITY_LABEL } from './labels'
import type { DepartmentRef, Indicators, Person } from './plans'

export interface Countdown {
  fecha: string
  /** Negativo = la fecha ya pasó. */
  dias: number
  /** Faltan pocos (lo decide la API con los días de aviso). */
  urgente: boolean
  /** Inicio del plan; con él, "Día X de Y" (null si el plan no tiene inicio válido). */
  inicio: string | null
  /** Hoy es el día X del plan (0 antes de empezar; nunca más que Y). */
  dia: number | null
  total_dias: number | null
  /** X / Y (0..1), calculado por la API. */
  transcurrido: number | null
}

export interface Group {
  /** null = sin dato. */
  valor: string | null
  total: number
  completadas: number
  /** 0..1 o null sin base. */
  avance: number | null
}

export interface Week {
  semana: string
  planeadas: number
  /** null en semanas futuras. */
  cumplidas: number | null
}

export interface DashboardSummary {
  por_estado: Record<string, number>
  por_condicion: Record<string, number>
  indicadores: Indicators
  por_prioridad: Group[]
  por_categoria: Group[]
  por_distrito: Group[]
  por_finca: Group[]
  serie_semanal: Week[]
}

export interface FilterOptions {
  distritos: string[]
  fincas: string[]
  categorias: string[]
}

export interface PlanDashboard {
  plan_id: number
  hoy_planta: string
  conteo_regresivo: Countdown | null
  fecha_fin: string | null
  resumen: DashboardSummary
  opciones: FilterOptions
}

export interface ListedAction {
  id: number
  plan_id: number
  plan: string
  seq: number
  accion: string
  responsable: Person | null
  fecha_limite: string
  condicion: string
}

export interface ScopeDashboard {
  hoy_planta: string
  departamento: DepartmentRef | null
  conteo_regresivo: Countdown | null
  resumen: DashboardSummary
  departamentos: {
    departamento: DepartmentRef
    planes_activos: number
    indicadores: Indicators
    conteo_regresivo: Countdown | null
  }[]
  opciones: FilterOptions
  acciones: ListedAction[]
  acciones_total: number
}

export interface DashboardFilters {
  distrito?: string
  finca?: string
  categoria?: string
  prioridad?: string
  condicion?: string
}

export const FILTER_KEYS = ['distrito', 'finca', 'categoria', 'prioridad', 'condicion'] as const
export type FilterKey = (typeof FILTER_KEYS)[number]

export const FILTER_LABEL: Record<FilterKey, string> = {
  distrito: 'Distrito',
  finca: 'Finca',
  categoria: 'Categoría',
  prioridad: 'Prioridad',
  condicion: 'Condición',
}

/** Consulta de los filtros (solo los que tienen valor, en orden fijo). */
export function filtersQuery(f: DashboardFilters, extra: Record<string, string> = {}): string {
  const qs = new URLSearchParams(extra)
  for (const k of FILTER_KEYS) {
    const v = f[k]
    if (v) qs.set(k, v)
  }
  const s = qs.toString()
  return s ? `?${s}` : ''
}

/** Valor visible de un filtro activo (etiquetas para códigos). */
export function filterValueLabel(key: FilterKey, value: string): string {
  if (key === 'prioridad') return labelOf(PRIORITY_LABEL, value)
  if (key === 'condicion') return labelOf(CONDITION_LABEL, value)
  return value
}

export const NO_DATA = 'Sin dato'

/** Si una acción del plan (ya cargada) entra en el grupo elegido: la lista bajo el tablero del plan. */
export function matchesFilters(
  a: { distrito: string | null; finca: string | null; categoria: string | null; prioridad: string; condicion: string },
  f: DashboardFilters,
): boolean {
  return FILTER_KEYS.every((k) => !f[k] || a[k] === f[k])
}

/**
 * Orden de los segmentos de la dona: vecinos de tono distinto (rojo, azul, naranja, verde, gris, amarillo, verde
 * azulado). El color de cada condición es el mismo de su etiqueta (`CONDITION_COLOR`), nunca uno propio del gráfico,
 * y nunca va solo: cada segmento tiene etiqueta, número, % y tabla equivalente.
 */
export const CONDITION_ORDER = [
  'vencida',
  'en_revision',
  'por_vencer',
  'al_dia',
  'cancelada',
  'cumplida_tarde',
  'cumplida',
]

/** Tono de Mantine de los gráficos para un color de `CONDITION_COLOR` (el texto de las etiquetas usa el mismo). */
export const CHART_SHADE = 6

export interface Slice {
  condicion: string
  name: string
  value: number
  /** Color de Mantine (p. ej. "red.6"), el de la etiqueta de la condición. */
  color: string
  /** Variable CSS del mismo color, para la muestra de la leyenda. */
  cssVar: string
}

/** Segmentos con valor > 0, en orden fijo (el color sigue a la condición, nunca a su posición). */
export function conditionSlices(porCondicion: Record<string, number>): Slice[] {
  return CONDITION_ORDER.filter((c) => (porCondicion[c] ?? 0) > 0).map((c) => {
    const base = CONDITION_COLOR[c] ?? 'gray'
    return {
      condicion: c,
      name: labelOf(CONDITION_LABEL, c),
      value: porCondicion[c],
      color: `${base}.${CHART_SHADE}`,
      cssVar: `var(--mantine-color-${base}-${CHART_SHADE})`,
    }
  })
}

export interface BarRow {
  /** Valor real del grupo (para filtrar); null = sin dato. */
  valor: string | null
  nombre: string
  Completadas: number
  Pendientes: number
  avance: number | null
}

/** Barras apiladas completadas + pendientes por grupo; como máximo `max` grupos (el resto se resume aparte). */
export function groupBars(groups: Group[], max = 12): { rows: BarRow[]; hidden: number } {
  const rows = groups.slice(0, max).map((g) => ({
    valor: g.valor,
    nombre: g.valor ?? NO_DATA,
    Completadas: g.completadas,
    Pendientes: g.total - g.completadas,
    avance: g.avance,
  }))
  return { rows, hidden: Math.max(0, groups.length - max) }
}

export interface WeekPoint {
  semana: string
  etiqueta: string
  Planeadas: number
  Cumplidas: number | null
}

/** Puntos de la curva semanal: etiqueta dd/mm del lunes. */
export function weeklyPoints(weeks: Week[]): WeekPoint[] {
  return weeks.map((w) => ({
    semana: w.semana,
    etiqueta: formatDate(w.semana).slice(0, 5),
    Planeadas: w.planeadas,
    Cumplidas: w.cumplidas,
  }))
}

/** "Día X de Y" del plan (null si la API no lo envía). */
export function dayOfPlanText(c: Countdown): string | null {
  if (c.dia === null || c.total_dias === null) return null
  if (c.dia === 0) return `Aún no empieza · ${c.total_dias} días en total`
  return `Día ${c.dia} de ${c.total_dias}`
}

/** Texto del conteo regresivo. */
export function countdownText(c: Countdown): string {
  if (c.dias === 0) return 'Finaliza hoy'
  if (c.dias < 0) return `Finalizó hace ${-c.dias} ${c.dias === -1 ? 'día' : 'días'}`
  return `${c.dias === 1 ? 'Falta 1 día' : `Faltan ${c.dias} días`}`
}

export function usePlanDashboard(planId: number, filters: DashboardFilters) {
  return useQuery({
    queryKey: ['plan', planId, 'tablero', filters],
    queryFn: () => api<PlanDashboard>(`/api/v1/plans/${planId}/tablero${filtersQuery(filters)}`),
    placeholderData: (prev) => prev,
  })
}

export function useScopeDashboard(departmentId: number | null, filters: DashboardFilters, enabled: boolean) {
  const extra: Record<string, string> = departmentId ? { departamento_id: String(departmentId) } : {}
  return useQuery({
    queryKey: ['indicadores', 'tablero', departmentId, filters],
    queryFn: () => api<ScopeDashboard>(`/api/v1/tablero${filtersQuery(filters, extra)}`),
    placeholderData: (prev) => prev,
    enabled,
  })
}
