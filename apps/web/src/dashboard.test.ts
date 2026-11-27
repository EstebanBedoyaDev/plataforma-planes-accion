import { describe, expect, it } from 'vitest'

import {
  areaOptions,
  conditionCards,
  type Countdown,
  countdownText,
  dayOfPlanText,
  filtersQuery,
  groupBars,
  hasFilters,
  matchesFilters,
  pctLabelPlacement,
  progressRows,
  scopeTitle,
  showAreaFilter,
  statusCards,
  weeklyPoints,
} from './dashboard'

const cd = (over: Partial<Countdown> = {}): Countdown => ({
  fecha: '2026-10-20',
  dias: 9,
  urgente: true,
  inicio: '2026-09-01',
  dia: 41,
  total_dias: 50,
  transcurrido: 0.82,
  ...over,
})

describe('tablero', () => {
  it('consulta solo con los filtros que tienen valor, en orden fijo', () => {
    expect(filtersQuery({})).toBe('')
    expect(filtersQuery({ condicion: 'vencida', distrito: 'Norte Uno', finca: '' })).toBe(
      '?distrito=Norte+Uno&condicion=vencida',
    )
    expect(filtersQuery({ prioridad: 'alta' }, { departamento_id: '3' })).toBe('?departamento_id=3&prioridad=alta')
    expect(filtersQuery({ estado: 'pendiente', area: 'Obra civil' })).toBe('?area=Obra+civil&estado=pendiente')
  })

  it('las áreas del alcance se repiten en la consulta y cuentan como filtro', () => {
    expect(filtersQuery({ areas: ['5', '7:Ingeniería'] })).toBe('?areas=5&areas=7%3AIngenier%C3%ADa')
    expect(hasFilters({})).toBe(false)
    expect(hasFilters({ areas: [] })).toBe(false)
    expect(hasFilters({ areas: ['5'] })).toBe(true)
    expect(hasFilters({ estado: 'en_progreso' })).toBe(true)
  })

  it('tarjetas por condición: todas en orden fijo, % sobre el total sin canceladas', () => {
    const cards = conditionCards({ cumplida: 2, vencida: 1, al_dia: 1 })
    expect(cards.map((c) => [c.label, c.value])).toEqual([
      ['Vencida', 1],
      ['Por vencer', 0],
      ['Al día', 1],
      ['En revisión', 0],
      ['Cumplida', 2],
      ['Cumplida tarde', 0],
    ])
    expect(cards.map((c) => c.pct)).toEqual([0.25, 0, 0.25, 0, 0.5, 0])
    // mismos colores que las etiquetas de condición (CONDITION_COLOR), no una paleta propia
    expect(cards[0].color).toBe('red.6')
    expect(cards[4].color).toBe('teal.6')
  })

  it('canceladas solo si hay, al final y fuera del total', () => {
    const cards = conditionCards({ vencida: 1, cancelada: 3 })
    expect(cards).toHaveLength(7)
    expect(cards[6]).toMatchObject({ condicion: 'cancelada', value: 3, pct: null })
    expect(cards[0].pct).toBe(1)
    expect(conditionCards({}).every((c) => c.pct === null && c.value === 0)).toBe(true)
  })

  it('tarjetas por estado: total, sin empezar y en progreso (sin repetir las de condición)', () => {
    const cards = statusCards({ pendiente: 3, en_progreso: 1, en_revision: 2, completada: 4, cancelada: 1 }, 10)
    expect(cards.map((c) => [c.estado, c.label, c.value, c.pct])).toEqual([
      [null, 'Total', 10, null],
      ['pendiente', 'Sin empezar', 3, 0.3],
      ['en_progreso', 'En progreso', 1, 0.1],
    ])
    expect(statusCards({}, 0)[1].pct).toBeNull()
  })

  it('barras de avance de distrito y finca: orden de la API, sin grupos sin dato', () => {
    const rows = progressRows([
      { valor: 'Sur', total: 1, completadas: 1, avance: 1 },
      { valor: 'Norte', total: 4, completadas: 1, avance: 0.25 },
      { valor: null, total: 2, completadas: 0, avance: 0 },
    ])
    expect(rows).toEqual([
      { valor: 'Sur', avance: 1, completadas: 1, total: 1 },
      { valor: 'Norte', avance: 0.25, completadas: 1, total: 4 },
    ])
  })

  it('opciones del filtro Área: cada departamento y sus áreas', () => {
    const opts = areaOptions([
      { departamento: { id: 2, codigo: 'RH', nombre: 'Recursos Humanos' }, areas: [] },
      { departamento: { id: 5, codigo: 'INF', nombre: 'Infraestructura' }, areas: ['Contraloría', 'Ingeniería'] },
    ])
    expect(opts).toEqual([
      { value: '2', label: 'Recursos Humanos' },
      { value: '5', label: 'Infraestructura' },
      { value: '5:Contraloría', label: 'Infraestructura · Contraloría' },
      { value: '5:Ingeniería', label: 'Infraestructura · Ingeniería' },
    ])
  })

  it('barras apiladas de categoría con tope de grupos', () => {
    const groups = Array.from({ length: 14 }, (_, i) => ({ valor: `G${i}`, total: 3, completadas: 1, avance: 1 / 3 }))
    const { rows, hidden } = groupBars(groups)
    expect(rows).toHaveLength(12)
    expect(hidden).toBe(2)
    expect(rows[0]).toEqual({ valor: 'G0', nombre: 'G0', Completadas: 1, Pendientes: 2, avance: 1 / 3 })
  })

  it('curva semanal con etiqueta dd/mm sin pasar por Date', () => {
    expect(weeklyPoints([{ semana: '2026-10-05', planeadas: 3, cumplidas: null }])).toEqual([
      { semana: '2026-10-05', etiqueta: '05/10', Planeadas: 3, Cumplidas: null },
    ])
  })

  it('texto del conteo regresivo', () => {
    expect(countdownText(cd())).toBe('Faltan 9 días')
    expect(countdownText(cd({ dias: 1 }))).toBe('Falta 1 día')
    expect(countdownText(cd({ dias: 0 }))).toBe('Finaliza hoy')
    expect(countdownText(cd({ dias: -3 }))).toBe('Finalizó hace 3 días')
  })

  it('la lista del plan usa los mismos filtros', () => {
    const a = {
      distrito: 'Norte',
      finca: null,
      categoria: 'Techos',
      area: 'Obra',
      prioridad: 'alta',
      estado: 'en_progreso',
      condicion: 'vencida',
    }
    expect(matchesFilters(a, {})).toBe(true)
    expect(matchesFilters(a, { distrito: 'Norte', condicion: 'vencida' })).toBe(true)
    expect(matchesFilters(a, { finca: 'Uno' })).toBe(false)
    expect(matchesFilters(a, { area: 'Obra', estado: 'en_progreso' })).toBe(true)
    expect(matchesFilters(a, { estado: 'pendiente' })).toBe(false)
    expect(matchesFilters({ ...a, area: null }, { area: 'Obra' })).toBe(false)
  })

  it('día del plan', () => {
    expect(dayOfPlanText(cd())).toBe('Día 41 de 50')
    expect(dayOfPlanText(cd({ dia: 0 }))).toBe('Aún no empieza · 50 días en total')
    expect(dayOfPlanText(cd({ dia: null, total_dias: null, inicio: null }))).toBeNull()
  })

  it('el % de la barra va dentro si cabe; si no, a su lado; si tampoco, junto al conteo', () => {
    expect(pctLabelPlacement(0.5, 200)).toBe('inside') // 100 px de relleno
    expect(pctLabelPlacement(0.1, 200)).toBe('outside') // 20 px: no cabe dentro, sí en el resto
    expect(pctLabelPlacement(0, 200)).toBe('outside')
    expect(pctLabelPlacement(0.5, 60)).toBe('aside') // 30 px a cada lado: no cabe en ninguno
    expect(pctLabelPlacement(1, 60)).toBe('inside')
    expect(pctLabelPlacement(0.4, 0)).toBe('aside') // aún sin medir
  })

  it('título del alcance: el departamento si solo hay uno', () => {
    const dep = (id: number, nombre: string) => ({ departamento: { id, codigo: `D${id}`, nombre }, areas: [] })
    const base = { departamento: null, alcances: [dep(1, 'Uno'), dep(2, 'Dos')] }
    expect(scopeTitle({ ...base, alcance: 'planta' })).toBe('Toda la planta')
    expect(scopeTitle({ ...base, alcance: 'departamentos' })).toBe('Mis departamentos')
    expect(scopeTitle({ ...base, alcance: 'departamentos', alcances: [dep(2, 'Dos')] })).toBe('Dos')
    expect(scopeTitle({ ...base, alcance: 'planta', alcances: [dep(2, 'Dos')] })).toBe('Toda la planta')
    expect(
      scopeTitle({ alcance: 'departamento', departamento: { id: 3, codigo: 'D3', nombre: 'Tres' }, alcances: [] }),
    ).toBe('Tres')
  })

  it('el filtro Área se oculta con un solo departamento sin áreas', () => {
    const d = { id: 1, codigo: 'RH', nombre: 'RH' }
    expect(showAreaFilter([{ departamento: d, areas: [] }])).toBe(false)
    expect(showAreaFilter([{ departamento: d, areas: ['Ing'] }])).toBe(true)
    expect(showAreaFilter([{ departamento: d, areas: [] }, { departamento: { ...d, id: 2 }, areas: [] }])).toBe(true)
    expect(showAreaFilter([])).toBe(false)
  })
})
