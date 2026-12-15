// Inicio (rediseño pedido por el cliente, 2026-11-29). Solo da forma a lo que entrega la API para el alcance del
// usuario (planta o sus departamentos): no decide permisos ni calcula condiciones.
import type { DepartmentRole, GlobalRole } from './auth'
import type { CalendarEntry } from './calendarEvents'
import { type DashboardFilters, type DashboardKind, filtersToSearch } from './dashboard'
import { toDay, toIso, weekday } from './dates'
import { type EvolutionPoint, formatDelta, weeklyBars } from './evolution'
import { DEPT_ROLE_LABEL, GLOBAL_ROLE_LABEL, MONTHS } from './labels'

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

// ---------- inicio con más impacto (fase 11, ref. 02) ----------

const DEPT_ROLE_RANK = ['jefe', 'responsable', 'consulta'] as const

/** Chip del encabezado: el rol global («Aprobador», «Gerencia»…) o, para un usuario, su rol de departamento más alto
 * con los códigos («Jefe de departamento · RH»). Solo una etiqueta: no decide permisos. */
export function roleChip(me: { rol_global: GlobalRole; departamentos: DepartmentRole[] }): string {
  if (me.rol_global !== 'usuario') return GLOBAL_ROLE_LABEL[me.rol_global]
  for (const rol of DEPT_ROLE_RANK) {
    const codes = me.departamentos.filter((d) => d.rol === rol).map((d) => d.codigo)
    if (codes.length) return `${DEPT_ROLE_LABEL[rol]} · ${codes.join(', ')}`
  }
  return GLOBAL_ROLE_LABEL.usuario
}

/** «+3,2 pts vs. semana anterior» de la tarjeta de cumplimiento: la semana en curso frente a la anterior, con las
 * mismas semanas que «Cumplimiento semana a semana» (`weeklyBars`). Sin semana anterior con dato, null. */
export function weekDeltaText(points: EvolutionPoint[], hoy: string): string | null {
  const last = weeklyBars(points, hoy).at(-1)
  if (!last?.enCurso) return null
  const delta = formatDelta(last.delta)
  return delta && `${delta} vs. semana anterior`
}

/** Enlace de una tarjeta del encabezado: el tablero con su filtro si la persona ve un solo tipo de tablero (sus
 * números son los de ese tablero); con los dos, sin enlace: las filas de Áreas e Infraestructura de abajo enlazan cada
 * una al suyo. */
export function heroLink(kinds: readonly DashboardKind[], filter: DashboardFilters): string | undefined {
  if (kinds.length !== 1) return undefined
  const qs = filtersToSearch(filter).toString()
  return `/indicadores/${kinds[0]}${qs ? `?${qs}` : ''}`
}

/** «#7 · Recursos Humanos» de una acción en las listas del inicio (N.º dentro de su plan). */
export function actionRef(a: { seq: number; departamento: { nombre: string } }): string {
  return `#${a.seq} · ${a.departamento.nombre}`
}

/** Unidad junto al número de una tarjeta del encabezado: «acción» con 1 y «acciones» con cualquier otro (0 incluido);
 * sin número todavía (cargando), el plural. */
export function heroUnit(n: number | null | undefined, singular: string, plural: string): string {
  return n === 1 ? singular : plural
}
