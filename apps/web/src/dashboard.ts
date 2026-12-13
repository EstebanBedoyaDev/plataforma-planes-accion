// Tableros (fase 8, reglas-negocio §4.1). La API calcula todo (agregados, condición, conteo regresivo y si es
// urgente) con "hoy" de la planta; aquí solo se da forma a los datos para los gráficos y se arma la consulta.
import { useQuery } from '@tanstack/react-query'

import { api } from './api'
import { ACTION_STATUS_LABEL, CONDITION_COLOR, CONDITION_LABEL, formatDate, labelOf, PRIORITY_LABEL } from './labels'
import type { DepartmentRef, Indicators, Person } from './plans'

export interface Countdown {
  fecha: string
  /** 23:59:59 de `fecha` en la planta, en UTC (ISO con Z): los círculos solo restan instantes. */
  fin: string
  /** Plan cuya fecha meta se muestra (enlace a su tablero). */
  plan: { id: number; titulo: string } | null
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
  /** null = sin dato (solo prioridad: distrito, finca, categoría y área nunca lo traen). */
  valor: string | null
  /** Etiqueta visible si no es el propio valor (departamentos: valor = id para el filtro "Área"). */
  nombre?: string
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
  por_area: Group[]
  serie_semanal: Week[]
  /** Estados agrupados del filtro (la regla vive en la API): «en_proceso» = en progreso o en revisión. */
  grupos_estado: Record<string, string[]>
  en_proceso: number
}

export interface FilterOptions {
  distritos: string[]
  fincas: string[]
  categorias: string[]
  areas: string[]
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

export interface ScopeOption {
  departamento: DepartmentRef
  areas: string[]
}

export interface ScopeDashboard {
  hoy_planta: string
  /** Sin departamento: la planta (quien ve todo) o los departamentos del usuario. */
  alcance: 'planta' | 'departamentos' | 'departamento'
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
  /** Filtro "Área": cada departamento visible con sus áreas (no cambia con los filtros). */
  alcances: ScopeOption[]
  acciones: ListedAction[]
  acciones_total: number
}

export interface DashboardFilters {
  distrito?: string
  finca?: string
  categoria?: string
  /** Tablero del plan: un área del plan. */
  area?: string
  prioridad?: string
  estado?: string
  condicion?: string
  /** Tablero de planta/departamentos: "id" (departamento entero) o "id:área"; unión, solo reduce. */
  areas?: string[]
}

/** Filtros de un solo valor (el de áreas del alcance es una lista aparte). */
export const FILTER_KEYS = ['distrito', 'finca', 'categoria', 'area', 'prioridad', 'estado', 'condicion'] as const
export type FilterKey = (typeof FILTER_KEYS)[number]

export const FILTER_LABEL: Record<FilterKey, string> = {
  distrito: 'Distrito',
  finca: 'Finca',
  categoria: 'Categoría',
  area: 'Área',
  prioridad: 'Prioridad',
  estado: 'Estado',
  condicion: 'Condición',
}

/** Consulta de los filtros (solo los que tienen valor, en orden fijo; `areas` se repite). */
export function filtersQuery(f: DashboardFilters, extra: Record<string, string> = {}): string {
  const qs = new URLSearchParams(extra)
  for (const k of FILTER_KEYS) {
    const v = f[k]
    if (v) qs.set(k, v)
  }
  for (const token of f.areas ?? []) qs.append('areas', token)
  const s = qs.toString()
  return s ? `?${s}` : ''
}

/** Hay algún filtro activo. */
export function hasFilters(f: DashboardFilters): boolean {
  return FILTER_KEYS.some((k) => f[k]) || (f.areas?.length ?? 0) > 0
}

/** Filtros que van en la URL de los tableros (enlaces del inicio y "Ver tablero"). */
export function filtersFromSearch(params: URLSearchParams): DashboardFilters {
  const out: DashboardFilters = {}
  for (const k of FILTER_KEYS) {
    const v = params.get(k)
    if (v) out[k] = v
  }
  const areas = params.getAll('areas').filter(Boolean)
  if (areas.length) out.areas = areas
  return out
}

/** Tablero general (planta/departamentos, filtro múltiple "Área") o de un plan. */
export type DashboardScope = 'general' | 'plan'

/**
 * Listas de la barra de filtros de cada tablero (ajustes del cliente, 2026-11-29, reglas-negocio §4.1). Áreas: solo
 * el filtro múltiple "Área" (en el plan, su área). Infraestructura: además distrito, finca, categoría y prioridad.
 * Estado y condición nunca son listas: los aplican las tarjetas y quedan a la vista como chip que se puede quitar.
 */
export function filterSelects(kind: DashboardKind, scope: DashboardScope): FilterKey[] {
  const area: FilterKey[] = scope === 'plan' ? ['area'] : [] // en el general, el área va en el filtro múltiple
  const infra: FilterKey[] = kind === 'infraestructura' ? ['distrito', 'finca', 'categoria', 'prioridad'] : []
  return [...area, ...infra]
}

/** Quita de un enlace los filtros que el tablero no ofrece (ni como lista ni como tarjeta): nunca uno oculto activo. */
export function sanitizeFilters(f: DashboardFilters, kind: DashboardKind, scope: DashboardScope): DashboardFilters {
  const allowed = new Set<FilterKey>([...filterSelects(kind, scope), 'estado', 'condicion'])
  const out: DashboardFilters = {}
  for (const k of FILTER_KEYS) if (allowed.has(k) && f[k]) out[k] = f[k]
  if (scope === 'general' && f.areas?.length) out.areas = f.areas
  return out
}

interface DepartmentRowLike {
  departamento: { id: number; codigo: string; nombre: string }
  indicadores: { total: number; completadas: number }
}

/** Barras por departamento del tablero de Áreas: % completadas sobre el total sin canceladas, de las filas que ya
 * trae la API (respetan los filtros). Sin departamentos vacíos; orden como distrito y finca (% de avance, más
 * acciones, nombre). `valor` = id: al pulsar, filtro "Área" con ese departamento. */
export function departmentGroups(rows: DepartmentRowLike[]): Group[] {
  const live = rows.filter((r) => r.indicadores.total > 0)
  // El nombre no es único en la BD (el código sí): dos homónimos llevan su código para no fundirse en el gráfico
  const seen = new Map<string, number>()
  for (const r of live) seen.set(r.departamento.nombre, (seen.get(r.departamento.nombre) ?? 0) + 1)
  return live
    .map((r) => ({
      valor: String(r.departamento.id),
      nombre:
        (seen.get(r.departamento.nombre) ?? 0) > 1
          ? `${r.departamento.codigo} · ${r.departamento.nombre}`
          : r.departamento.nombre,
      total: r.indicadores.total,
      completadas: r.indicadores.completadas,
      avance: r.indicadores.completadas / r.indicadores.total,
    }))
    .sort((a, b) => b.avance - a.avance || b.total - a.total || a.nombre.localeCompare(b.nombre, 'es'))
}

export function filtersToSearch(f: DashboardFilters): URLSearchParams {
  return new URLSearchParams(filtersQuery(f).slice(1))
}

/** Etiqueta del estado agrupado «en_proceso» (qué estados agrupa lo dice la API: `resumen.grupos_estado`). */
export const IN_PROCESS_LABEL = 'En proceso'

/** Valor visible de un filtro activo (etiquetas para códigos). */
export function filterValueLabel(key: FilterKey, value: string): string {
  if (key === 'prioridad') return labelOf(PRIORITY_LABEL, value)
  if (key === 'estado' && value === 'en_proceso') return IN_PROCESS_LABEL
  if (key === 'estado') return labelOf(ACTION_STATUS_LABEL, value)
  if (key === 'condicion') return labelOf(CONDITION_LABEL, value)
  return value
}

export const NO_DATA = 'Sin dato'

/** Si una acción del plan (ya cargada) entra en el grupo elegido: la lista bajo el tablero del plan. */
export function matchesFilters(
  a: {
    distrito: string | null
    finca: string | null
    categoria: string | null
    area: string | null
    prioridad: string
    estado: string
    condicion: string
  },
  f: DashboardFilters,
  /** `resumen.grupos_estado` de la API (p. ej. «en_proceso»). */
  groups: Record<string, string[]> = {},
): boolean {
  return FILTER_KEYS.every((k) => {
    const wanted = f[k]
    if (!wanted) return true
    return k === 'estado' ? (groups[wanted] ?? [wanted]).includes(a.estado) : a[k] === wanted
  })
}

/** Tono de Mantine de las tarjetas para un color de `CONDITION_COLOR` (el texto de las etiquetas usa el mismo). */
export const CHART_SHADE = 6

/** Condiciones que suman al total del % (sin canceladas). */
export const CONDITION_ORDER = ['vencida', 'por_vencer', 'al_dia', 'en_revision', 'cumplida', 'cumplida_tarde']

export interface ConditionCard {
  condicion: string
  label: string
  value: number
  /** Sobre el total sin canceladas (0..1); null para canceladas (fuera del total) o sin acciones. */
  pct: number | null
  /** Color de Mantine (p. ej. "red.6"), el de la etiqueta de la condición: nunca va solo (texto y número). */
  color: string
  /** Filtro que aplica al pulsarla. */
  filter: DashboardFilters
}

/**
 * Tarjetas «Por condición» (pedido del cliente, 2026-11-29): Vencida, Por vencer y Cumplida (siempre, también en 0);
 * Cancelada al final y solo si hay. «Cumplida» = todas las completadas (cumplida + cumplida tarde) y filtra por estado
 * completada; los chips de cada acción siguen distinguiendo ambas. El % es sobre el total sin canceladas.
 */
export function conditionCards(porCondicion: Record<string, number>): ConditionCard[] {
  const n = (c: string) => porCondicion[c] ?? 0
  const total = CONDITION_ORDER.reduce((acc, c) => acc + n(c), 0)
  const pct = (v: number) => (total ? v / total : null)
  const card = (c: string, value: number, filter: DashboardFilters): ConditionCard => ({
    condicion: c,
    label: labelOf(CONDITION_LABEL, c),
    value,
    pct: c === 'cancelada' ? null : pct(value),
    color: `${CONDITION_COLOR[c] ?? 'gray'}.${CHART_SHADE}`,
    filter,
  })
  const cards = [
    card('vencida', n('vencida'), { condicion: 'vencida' }),
    card('por_vencer', n('por_vencer'), { condicion: 'por_vencer' }),
    card('cumplida', n('cumplida') + n('cumplida_tarde'), { estado: 'completada' }),
  ]
  return n('cancelada') > 0 ? [...cards, card('cancelada', n('cancelada'), { condicion: 'cancelada' })] : cards
}

export interface StatusCard {
  estado: string
  label: string
  value: number
  /** Sobre el total sin canceladas (0..1); null sin acciones. */
  pct: number | null
}

/**
 * Fila "Por estado" (igual que el inicio, 2026-11-29): Total (sin canceladas) = Sin empezar + En proceso +
 * Completadas. «En proceso» es el conteo agrupado de la API (en progreso + en revisión) y filtra `estado=en_proceso`.
 */
export function statusCards(
  s: Pick<DashboardSummary, 'por_estado' | 'en_proceso'> & { indicadores: { total: number } },
): StatusCard[] {
  const total = s.indicadores.total
  const card = (estado: string, label: string, value: number): StatusCard => ({
    estado,
    label,
    value,
    pct: total ? value / total : null,
  })
  return [
    card('pendiente', 'Sin empezar', s.por_estado.pendiente ?? 0),
    card('en_proceso', IN_PROCESS_LABEL, s.en_proceso),
    card('completada', 'Completadas', s.por_estado.completada ?? 0),
  ]
}

export interface ProgressRow {
  valor: string
  nombre: string
  /** 0..1 (completadas / total sin canceladas). */
  avance: number
  completadas: number
  total: number
}

/** Barras de % de avance de distrito y finca, en el orden de la API (de mayor a menor avance). */
export function progressRows(groups: Group[]): ProgressRow[] {
  return groups
    .filter((g): g is Group & { valor: string } => g.valor !== null && g.total > 0)
    .map((g) => ({
      valor: g.valor,
      nombre: g.nombre ?? g.valor,
      avance: g.completadas / g.total,
      completadas: g.completadas,
      total: g.total,
    }))
}

/** Velocímetro de un departamento (Áreas, fase 11): `avance` null si no tiene acciones (se ve «—» y sin aguja). */
export interface GaugeRow {
  valor: string
  nombre: string
  avance: number | null
  completadas: number
  total: number
}

/** Un velocímetro por departamento, en el orden de la API (de mayor a menor avance). */
export function departmentGauges(groups: Group[]): GaugeRow[] {
  return groups
    .filter((g): g is Group & { valor: string } => g.valor !== null)
    .map((g) => ({
      valor: g.valor,
      nombre: g.nombre ?? g.valor,
      avance: g.total > 0 ? g.avance : null, // el de la API: la web no recalcula el KPI
      completadas: g.completadas,
      total: g.total,
    }))
}

/** Opciones del filtro "Área": cada departamento visible y, debajo, sus áreas ("Infraestructura · Ingeniería"). */
export function areaOptions(alcances: ScopeOption[]): { value: string; label: string }[] {
  return alcances.flatMap(({ departamento: d, areas }) => [
    { value: String(d.id), label: d.nombre },
    ...areas.map((a) => ({ value: `${d.id}:${a}`, label: `${d.nombre} · ${a}` })),
  ])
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
    nombre: g.nombre ?? g.valor ?? NO_DATA,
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

/** "Faltan 5 días", "Finaliza hoy", "Finalizó hace 2 días" (días enteros que calcula la API o `dates.ts`). */
export function daysLeftText(dias: number): string {
  if (dias === 0) return 'Finaliza hoy'
  if (dias < 0) return `Finalizó hace ${-dias} ${dias === -1 ? 'día' : 'días'}`
  return dias === 1 ? 'Falta 1 día' : `Faltan ${dias} días`
}

/** Texto del conteo regresivo (lo que oye el lector de pantalla). */
export function countdownText(c: Countdown): string {
  return daysLeftText(c.dias)
}

export function usePlanDashboard(planId: number, filters: DashboardFilters) {
  return useQuery({
    queryKey: ['plan', planId, 'tablero', filters],
    queryFn: () => api<PlanDashboard>(`/api/v1/plans/${planId}/tablero${filtersQuery(filters)}`),
    placeholderData: (prev) => prev,
  })
}

/** Tablero de áreas o de infraestructura (tipo del departamento, reglas-negocio §4.1). */
export type DashboardKind = 'areas' | 'infraestructura'

export function useScopeDashboard(
  departmentId: number | null,
  filters: DashboardFilters,
  enabled: boolean,
  tipo?: DashboardKind,
) {
  const extra: Record<string, string> = departmentId ? { departamento_id: String(departmentId) } : {}
  if (tipo) extra.tipo = tipo
  return useQuery({
    queryKey: ['indicadores', 'tablero', departmentId, tipo ?? null, filters],
    queryFn: () => api<ScopeDashboard>(`/api/v1/tablero${filtersQuery(filters, extra)}`),
    placeholderData: (prev) => prev,
    enabled,
  })
}

/** Ancho que necesita la etiqueta "100 %" de una barra (px, con margen). */
export const PCT_LABEL_PX = 44

/**
 * Dónde va el % de una barra de avance de `width` px: dentro del relleno si cabe; si no, en la parte vacía, justo
 * después del relleno; si tampoco cabe (barra muy angosta o aún sin medir), junto al conteo.
 */
export function pctLabelPlacement(avance: number, width: number): 'inside' | 'outside' | 'aside' {
  const filled = avance * width
  if (filled >= PCT_LABEL_PX) return 'inside'
  if (width - filled >= PCT_LABEL_PX) return 'outside'
  return 'aside'
}

const SCOPE_TITLE: Record<string, string> = { planta: 'Toda la planta', departamentos: 'Mis departamentos' }

/** Título del tablero de /indicadores: el departamento si el alcance tiene uno solo. */
export function scopeTitle(d: Pick<ScopeDashboard, 'alcance' | 'departamento' | 'alcances'>): string {
  if (d.departamento) return d.departamento.nombre
  if (d.alcance === 'departamentos' && d.alcances.length === 1) return d.alcances[0].departamento.nombre
  return SCOPE_TITLE[d.alcance] ?? ''
}

/** El filtro "Área" no aporta nada con un solo departamento sin áreas. */
export function showAreaFilter(alcances: ScopeOption[]): boolean {
  return alcances.length > 1 || alcances.some((a) => a.areas.length > 0)
}
