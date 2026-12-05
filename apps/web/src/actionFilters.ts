// Buscar y filtrar acciones en el detalle del plan (decisión del cliente, 2026-12-05; reglas-negocio §10). Solo da
// forma a lo que ya trae la API del plan: no decide permisos ni calcula la condición.
import { ACTION_STATUS_LABEL, byUrgency, CONDITION_LABEL, CONDITION_URGENCY, labelOf, PRIORITY_LABEL } from './labels'
import type { Action } from './plans'
import { normalizeText } from './text'

/** Filtros de selección, en el orden en que se muestran. */
export const SELECT_KEYS = [
  'condicion',
  'estado',
  'responsable',
  'area',
  'distrito',
  'finca',
  'categoria',
  'prioridad',
] as const
export type SelectKey = (typeof SELECT_KEYS)[number]

export const SELECT_LABEL: Record<SelectKey, string> = {
  condicion: 'Condición',
  estado: 'Estado',
  responsable: 'Responsable',
  area: 'Área',
  distrito: 'Distrito',
  finca: 'Finca',
  categoria: 'Categoría',
  prioridad: 'Prioridad',
}

/** Valor de `responsable` para las acciones sin responsable (en SSO las hay: el Aprobador las busca para asignarlas). */
export const NO_RESPONSIBLE = 'ninguno'
/** «Casi listas»: abiertas con avance desde este porcentaje. */
export const ALMOST_DONE_PCT = 90
const OPEN = new Set(['pendiente', 'en_progreso', 'en_revision'])

export type ActionFilters = { q: string; casiListas: boolean } & Partial<Record<SelectKey, string>>

export interface Option {
  value: string
  label: string
}
export type FilterOptions = Record<SelectKey, Option[]>

/** Claves de la URL (`?q=…&finca=…&casi_listas=1`). Las demás (`vista`, `accion`) no se tocan. */
const CASI_LISTAS = 'casi_listas'

export function filtersFromSearch(params: URLSearchParams): ActionFilters {
  const f: ActionFilters = { q: params.get('q') ?? '', casiListas: params.get(CASI_LISTAS) === '1' }
  for (const k of SELECT_KEYS) {
    const v = params.get(k)
    if (v) f[k] = v
  }
  return f
}

export function filtersToSearch(prev: URLSearchParams, f: ActionFilters): URLSearchParams {
  const next = new URLSearchParams(prev)
  if (f.q.trim()) next.set('q', f.q)
  else next.delete('q')
  if (f.casiListas) next.set(CASI_LISTAS, '1')
  else next.delete(CASI_LISTAS)
  for (const k of SELECT_KEYS) {
    const v = f[k]
    if (v) next.set(k, v)
    else next.delete(k)
  }
  return next
}

const byLabel = (a: Option, b: Option) => a.label.localeCompare(b.label, 'es')

function textOptions(values: (string | null)[]): Option[] {
  const seen = new Set(values.filter((v): v is string => !!v && v.trim() !== ''))
  return [...seen].map((v) => ({ value: v, label: v })).sort(byLabel)
}

function fixedOptions(present: Set<string>, order: string[], labels: Record<string, string>): Option[] {
  return order.filter((v) => present.has(v)).map((v) => ({ value: v, label: labelOf(labels, v) }))
}

/** Opciones sacadas del propio plan: solo valores que alguna acción tiene; sin ninguno, el filtro no se muestra. */
export function filterOptions(actions: readonly Action[]): FilterOptions {
  const people = new Map<number, string>()
  let withoutResponsible = false
  for (const a of actions) {
    if (a.responsable) people.set(a.responsable.id, a.responsable.nombre)
    else withoutResponsible = true
  }
  const responsable = [...people].map(([id, nombre]) => ({ value: String(id), label: nombre })).sort(byLabel)
  if (withoutResponsible) responsable.unshift({ value: NO_RESPONSIBLE, label: 'Sin responsable' })
  const conditionOrder = Object.keys(CONDITION_URGENCY).sort((a, b) => CONDITION_URGENCY[a] - CONDITION_URGENCY[b])
  return {
    condicion: fixedOptions(new Set(actions.map((a) => a.condicion)), conditionOrder, CONDITION_LABEL),
    estado: fixedOptions(new Set(actions.map((a) => a.estado)), Object.keys(ACTION_STATUS_LABEL), ACTION_STATUS_LABEL),
    responsable,
    area: textOptions(actions.map((a) => a.area)),
    distrito: textOptions(actions.map((a) => a.distrito)),
    finca: textOptions(actions.map((a) => a.finca)),
    categoria: textOptions(actions.map((a) => a.categoria)),
    prioridad: fixedOptions(new Set(actions.map((a) => a.prioridad)), Object.keys(PRIORITY_LABEL), PRIORITY_LABEL),
  }
}

/** Quita los valores que el plan ya no tiene (enlace viejo, acción reasignada): un filtro invisible no debe vaciar la
 * lista sin que se note. */
export function sanitizeFilters(f: ActionFilters, options: FilterOptions): ActionFilters {
  const out: ActionFilters = { q: f.q, casiListas: f.casiListas }
  for (const k of SELECT_KEYS) {
    const v = f[k]
    if (v && options[k].some((o) => o.value === v)) out[k] = v
  }
  return out
}

/** «12», «N.º 12», «N° 12», «no. 12» o «#12» buscan el N.º exacto; lo demás, cada palabra (en cualquier orden) en el
 * texto de la acción y del hallazgo. */
const SEQ_QUERY = /^(?:#|n\s*\.?\s*[º°o]?\s*\.?)?\s*(\d+)$/i

export function seqQuery(q: string): number | null {
  const m = SEQ_QUERY.exec(q.trim())
  return m ? Number(m[1]) : null
}

function matchesQuery(a: Action, q: string): boolean {
  const query = q.trim()
  if (!query) return true
  const seq = seqQuery(query)
  if (seq !== null) return a.seq === seq
  const text = normalizeText(`${a.accion}\n${a.hallazgo ?? ''}`)
  return normalizeText(query)
    .split(/\s+/)
    .every((word) => text.includes(word))
}

function value(a: Action, k: SelectKey): string | null {
  if (k === 'responsable') return a.responsable ? String(a.responsable.id) : NO_RESPONSIBLE
  return a[k]
}

export function isAlmostDone(a: Action): boolean {
  return OPEN.has(a.estado) && (a.avance ?? 0) >= ALMOST_DONE_PCT
}

export function filterActions(actions: readonly Action[], f: ActionFilters): Action[] {
  return actions.filter(
    (a) =>
      matchesQuery(a, f.q) &&
      (!f.casiListas || isAlmostDone(a)) &&
      SELECT_KEYS.every((k) => !f[k] || value(a, k) === f[k]),
  )
}

/** «Casi listas»: más avance primero (y, a igual avance, la más urgente); si no, la más urgente primero. */
export function sortActions(actions: Action[], f: ActionFilters): Action[] {
  if (!f.casiListas) return actions.sort(byUrgency)
  return actions.sort((a, b) => (b.avance ?? 0) - (a.avance ?? 0) || byUrgency(a, b))
}

/** Filtros de la parte plegable (en celular, «Filtros (n)»): las selecciones y «Casi listas»; el buscador va aparte. */
export function activeCount(f: ActionFilters): number {
  return SELECT_KEYS.filter((k) => f[k]).length + (f.casiListas ? 1 : 0)
}

export function hasFilters(f: ActionFilters): boolean {
  return f.q.trim() !== '' || activeCount(f) > 0
}

export const NO_FILTERS: ActionFilters = { q: '', casiListas: false }
