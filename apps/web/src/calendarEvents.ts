// Entradas del calendario (GET /api/v1/calendario) → eventos de día completo. Puro: sin la zona del navegador.
import { toDay, toIso } from './dates'
import { CONDITION_COLOR, conditionText, formatDate } from './labels'
import type { ActionStatus, Condition, DepartmentRef, Person } from './plans'

export interface CalendarEntry {
  accion_id: number
  plan_id: number
  plan_titulo: string
  departamento: DepartmentRef
  seq: number
  accion: string
  fecha_limite: string
  estado: ActionStatus
  condicion: Condition
  dias_restantes: number | null
  responsable: Person | null
}

export interface CalendarResponse {
  hoy_planta: string
  desde: string
  hasta: string
  entradas: CalendarEntry[]
}

export interface CalendarFilters {
  /** Oculta las completadas. */
  hideClosed: boolean
  /** Las canceladas van ocultas salvo que se pidan. */
  showCancelled: boolean
}

export function filterEntries(entries: CalendarEntry[], f: CalendarFilters): CalendarEntry[] {
  return entries.filter(
    (e) => (e.estado !== 'cancelada' || f.showCancelled) && !(f.hideClosed && e.estado === 'completada'),
  )
}

export interface CalendarEvent {
  id: string
  title: string
  /** Fecha límite tal cual (AAAA-MM-DD): evento de día completo, sin hora ni zona. */
  start: string
  allDay: true
  /** Enlace al detalle de la acción: los eventos son enlaces (teclado y lector de pantalla). */
  url: string
  backgroundColor: string
  borderColor: string
  extendedProps: { entry: CalendarEntry; conditionText: string }
}

/** Color de la condición (el mismo de los chips), como variable CSS de Mantine. */
export function conditionCssColor(condicion: string, shade = 6): string {
  return `var(--mantine-color-${CONDITION_COLOR[condicion] ?? 'gray'}-${shade})`
}

export function toEvents(entries: CalendarEntry[]): CalendarEvent[] {
  return entries.map((e) => ({
    id: String(e.accion_id),
    title: `${e.departamento.codigo} n.º ${e.seq} · ${e.accion}`,
    start: e.fecha_limite,
    allDay: true,
    url: `/planes/${e.plan_id}?accion=${e.accion_id}`,
    backgroundColor: conditionCssColor(e.condicion, 1),
    borderColor: conditionCssColor(e.condicion),
    extendedProps: { entry: e, conditionText: conditionText(e.condicion, e.dias_restantes) },
  }))
}

/**
 * Rango visible del calendario (fin exclusivo, como lo entrega FullCalendar con `timeZone: 'UTC'`) → `desde`/`hasta`
 * inclusivos para la API. Se lee en UTC: el resultado no depende de la zona del navegador.
 */
export function apiRange(start: Date, endExclusive: Date): { desde: string; hasta: string } {
  const desde = start.toISOString().slice(0, 10)
  return { desde, hasta: toIso(toDay(endExclusive.toISOString()) - 1) }
}

/** Texto accesible (y `title`) de una entrada: condición, acción, plan, fecha límite y responsable. */
export function entryLabel(e: CalendarEntry): string {
  return [
    conditionText(e.condicion, e.dias_restantes),
    `${e.departamento.codigo} · ${e.plan_titulo} · acción n.º ${e.seq}: ${e.accion}`,
    `Fecha límite ${formatDate(e.fecha_limite)}`,
    `Responsable: ${e.responsable?.nombre ?? 'sin asignar'}`,
  ].join('. ')
}
