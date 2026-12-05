import { describe, expect, it } from 'vitest'

import {
  activeCount,
  filterActions,
  filterOptions,
  filtersFromSearch,
  filtersToSearch,
  hasFilters,
  NO_FILTERS,
  NO_RESPONSIBLE,
  sanitizeFilters,
  seqQuery,
  sortActions,
  type ActionFilters,
} from './actionFilters'
import type { Action } from './plans'

const AS = {
  hallazgo: null,
  prioridad: 'media',
  distrito: null,
  finca: null,
  categoria: null,
  area: null,
  responsable: null,
  estado: 'pendiente',
  avance: 0,
  condicion: 'al_dia',
  dias_restantes: 30,
  fecha_limite: '2026-12-15',
} as const

const action = (seq: number, over: Partial<Action> = {}) => ({ ...AS, id: seq * 10, seq, accion: `Acción ${seq}`, ...over }) as Action
const ana = { id: 7, nombre: 'Ana Pérez' }
const beto = { id: 8, nombre: 'Beto Ruiz' }

const ids = (xs: Action[]) => xs.map((a) => a.seq)
const f = (over: Partial<ActionFilters>): ActionFilters => ({ ...NO_FILTERS, ...over })

const PLAN = [
  action(1, { accion: 'Reparar techo de la Bodega', finca: 'Fínca Ñaranjal', responsable: ana, prioridad: 'alta' }),
  action(2, { accion: 'Capacitar brigada', hallazgo: 'Falta de señalización en área de calderas', responsable: beto }),
  action(3, { accion: 'Comprar extintores', finca: 'La Esperanza', estado: 'en_progreso', avance: 95, condicion: 'vencida' }),
  action(4, { accion: 'Cerrar zanja', estado: 'completada', avance: 100, condicion: 'cumplida', responsable: ana }),
  action(12, { accion: 'Señalizar ruta', estado: 'en_progreso', avance: 90, responsable: beto, area: 'Mantenimiento' }),
]

describe('búsqueda', () => {
  it('sin distinguir tildes ni mayúsculas, en la acción y en el hallazgo', () => {
    expect(ids(filterActions(PLAN, f({ q: 'BODEGA' })))).toEqual([1])
    expect(ids(filterActions(PLAN, f({ q: 'senalizacion calderas' })))).toEqual([2])
    expect(ids(filterActions(PLAN, f({ q: 'señal' })))).toEqual([2, 12])
    expect(ids(filterActions(PLAN, f({ q: '  ' })))).toEqual([1, 2, 3, 4, 12])
  })

  it('un número busca el N.º exacto, también escrito como «N.º 12» o «#12»', () => {
    expect(ids(filterActions(PLAN, f({ q: '1' })))).toEqual([1])
    for (const q of ['12', 'N.º 12', 'n° 12', 'No. 12', '#12', ' n12 ']) expect(seqQuery(q)).toBe(12)
    expect(seqQuery('12 de octubre')).toBeNull()
  })
})

describe('filtros', () => {
  it('se combinan', () => {
    expect(ids(filterActions(PLAN, f({ responsable: '8', estado: 'en_progreso' })))).toEqual([12])
    expect(ids(filterActions(PLAN, f({ finca: 'Fínca Ñaranjal', prioridad: 'alta' })))).toEqual([1])
    expect(ids(filterActions(PLAN, f({ condicion: 'vencida', q: 'extintor' })))).toEqual([3])
  })

  it('«Sin responsable» encuentra las que no lo tienen', () => {
    expect(ids(filterActions(PLAN, f({ responsable: NO_RESPONSIBLE })))).toEqual([3])
  })

  it('«Casi listas»: abiertas con avance ≥ 90 %, la de más avance primero', () => {
    const got = sortActions(filterActions(PLAN, f({ casiListas: true })), f({ casiListas: true }))
    expect(ids(got)).toEqual([3, 12]) // la completada (100 %) no cuenta
  })

  it('sin «Casi listas», la más urgente primero', () => {
    expect(ids(sortActions(filterActions(PLAN, NO_FILTERS), NO_FILTERS))[0]).toBe(3) // vencida
  })
})

describe('opciones', () => {
  it('salen del plan: solo valores con datos, en orden', () => {
    const o = filterOptions(PLAN)
    expect(o.responsable).toEqual([
      { value: NO_RESPONSIBLE, label: 'Sin responsable' },
      { value: '7', label: 'Ana Pérez' },
      { value: '8', label: 'Beto Ruiz' },
    ])
    expect(o.finca.map((x) => x.value)).toEqual(['Fínca Ñaranjal', 'La Esperanza'])
    expect(o.area.map((x) => x.value)).toEqual(['Mantenimiento'])
    expect(o.distrito).toEqual([]) // sin datos: el filtro no se muestra
    expect(o.categoria).toEqual([])
    expect(o.estado.map((x) => x.value)).toEqual(['pendiente', 'en_progreso', 'completada'])
    expect(o.estado[1].label).toBe('En proceso')
    expect(o.condicion.map((x) => x.value)).toEqual(['vencida', 'al_dia', 'cumplida'])
    expect(o.prioridad.map((x) => x.value)).toEqual(['alta', 'media'])
  })

  it('sin acciones sin responsable, no hay «Sin responsable»', () => {
    expect(filterOptions([PLAN[0]]).responsable.map((x) => x.value)).toEqual(['7'])
  })

  it('un valor que el plan ya no tiene se descarta', () => {
    const o = filterOptions(PLAN)
    expect(sanitizeFilters(f({ finca: 'Otra', responsable: '7', q: 'x' }), o)).toEqual(f({ responsable: '7', q: 'x' }))
  })
})

describe('URL', () => {
  it('ida y vuelta, sin tocar vista ni accion', () => {
    const prev = new URLSearchParams('vista=cronograma&accion=30&finca=Vieja')
    const filters = f({ q: 'techo', finca: 'Fínca Ñaranjal', responsable: NO_RESPONSIBLE, casiListas: true })
    const next = filtersToSearch(prev, filters)
    expect(next.get('vista')).toBe('cronograma')
    expect(next.get('accion')).toBe('30')
    expect(next.get('casi_listas')).toBe('1')
    expect(next.get('responsable')).toBe('ninguno')
    expect(filtersFromSearch(next)).toEqual(filters)
    const cleared = filtersToSearch(next, NO_FILTERS)
    expect(cleared.toString()).toBe('vista=cronograma&accion=30')
  })

  it('cuenta los filtros plegables (sin el buscador)', () => {
    expect(activeCount(f({ q: 'x', finca: 'A', casiListas: true }))).toBe(2)
    expect(hasFilters(f({ q: 'x' }))).toBe(true)
    expect(hasFilters(f({ q: ' ' }))).toBe(false)
  })
})
