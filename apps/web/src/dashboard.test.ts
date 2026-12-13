import { describe, expect, it } from 'vitest'

import {
  areaOptions,
  conditionCards,
  type Countdown,
  countdownText,
  departmentGauges,
  departmentGroups,
  daysLeftText,
  filterSelects,
  filtersFromSearch,
  filtersQuery,
  filtersToSearch,
  filterValueLabel,
  groupBars,
  hasFilters,
  matchesFilters,
  pctLabelPlacement,
  progressRows,
  sanitizeFilters,
  scopeTitle,
  showAreaFilter,
  statusCards,
  weeklyPoints,
} from './dashboard'
import { formatRatio } from './labels'

const cd = (over: Partial<Countdown> = {}): Countdown => ({
  fecha: '2026-10-20',
  fin: '2026-10-21T05:59:59Z',
  plan: null,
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

  it('tarjetas por condición (pedido del cliente): vencida, por vencer y cumplida (todas las completadas)', () => {
    const cards = conditionCards({ cumplida: 2, cumplida_tarde: 1, vencida: 1, al_dia: 1, en_revision: 1 })
    expect(cards.map((c) => [c.label, c.value])).toEqual([
      ['Vencida', 1],
      ['Por vencer', 0],
      ['Cumplida', 3],
    ])
    // % sobre el total sin canceladas (las demás condiciones cuentan en la base aunque no tengan tarjeta)
    expect(cards.map((c) => c.pct)).toEqual([1 / 6, 0, 0.5])
    // «Cumplida» filtra por estado completada (cumplida y cumplida tarde); las demás, por su condición
    expect(cards.map((c) => c.filter)).toEqual([{ condicion: 'vencida' }, { condicion: 'por_vencer' }, { estado: 'completada' }])
    // mismos colores que las etiquetas de condición (CONDITION_COLOR), no una paleta propia
    expect(cards[0].color).toBe('red.6')
    expect(cards[2].color).toBe('teal.6')
  })

  it('canceladas solo si hay, al final y fuera del total', () => {
    const cards = conditionCards({ vencida: 1, cancelada: 3 })
    expect(cards).toHaveLength(4)
    expect(cards[3]).toMatchObject({ condicion: 'cancelada', value: 3, pct: null, filter: { condicion: 'cancelada' } })
    expect(cards[0].pct).toBe(1)
    expect(conditionCards({}).every((c) => c.pct === null && c.value === 0)).toBe(true)
  })

  it('filtros en la URL (los tableros se pueden enlazar)', () => {
    const f = filtersFromSearch(new URLSearchParams('estado=en_proceso&condicion=vencida&areas=5&areas=5:Obra&x=1'))
    expect(f).toEqual({ estado: 'en_proceso', condicion: 'vencida', areas: ['5', '5:Obra'] })
    expect(filtersFromSearch(new URLSearchParams(''))).toEqual({})
    expect(filtersToSearch({ estado: 'completada', areas: ['5'] }).toString()).toBe('estado=completada&areas=5')
  })

  it('«en proceso» agrupa en progreso y en revisión', () => {
    expect(filterValueLabel('estado', 'en_proceso')).toBe('En proceso')
    const a = { distrito: null, finca: null, categoria: null, area: null, prioridad: 'media', condicion: 'al_dia' }
    const groups = { en_proceso: ['en_progreso', 'en_revision'] } // como lo entrega la API
    expect(matchesFilters({ ...a, estado: 'en_revision' }, { estado: 'en_proceso' }, groups)).toBe(true)
    expect(matchesFilters({ ...a, estado: 'en_progreso' }, { estado: 'en_proceso' }, groups)).toBe(true)
    expect(matchesFilters({ ...a, estado: 'pendiente' }, { estado: 'en_proceso' }, groups)).toBe(false)
  })

  it('días que faltan', () => {
    expect(daysLeftText(5)).toBe('Faltan 5 días')
    expect(daysLeftText(1)).toBe('Falta 1 día')
    expect(daysLeftText(0)).toBe('Finaliza hoy')
    expect(daysLeftText(-1)).toBe('Finalizó hace 1 día')
    expect(daysLeftText(-3)).toBe('Finalizó hace 3 días')
  })

  it('tarjetas por estado: sin empezar + en proceso + completadas = N.º de actividades (sin tarjeta Total)', () => {
    const s = {
      por_estado: { pendiente: 3, en_progreso: 1, en_revision: 2, completada: 4, cancelada: 1 },
      en_proceso: 3, // lo calcula la API (en progreso + en revisión)
      indicadores: { total: 10 },
    }
    const cards = statusCards(s)
    expect(cards.map((c) => [c.estado, c.label, c.value, c.pct])).toEqual([
      ['pendiente', 'Sin empezar', 3, 0.3],
      ['en_proceso', 'En proceso', 3, 0.3],
      ['completada', 'Completadas', 4, 0.4],
    ])
    // El N.º de actividades va arriba (KPI): ningún número se repite en pantalla
    expect(cards.reduce((n, c) => n + c.value, 0)).toBe(s.indicadores.total)
    expect(statusCards({ por_estado: {}, en_proceso: 0, indicadores: { total: 0 } })[0].pct).toBeNull()
  })

  it('velocímetros por departamento: orden de la API; sin acciones, avance null (se ve «—» sin aguja)', () => {
    expect(
      departmentGauges([
        { valor: '2', nombre: 'Seguridad y Salud Ocupacional', total: 23, completadas: 12, avance: 0.5217 },
        { valor: '5', nombre: 'Agronomía', total: 0, completadas: 0, avance: null },
        { valor: null, total: 1, completadas: 0, avance: 0 },
      ]),
    ).toEqual([
      { valor: '2', nombre: 'Seguridad y Salud Ocupacional', avance: 0.5217, completadas: 12, total: 23 }, // el de la API
      { valor: '5', nombre: 'Agronomía', avance: null, completadas: 0, total: 0 },
    ])
  })

  it('barras de avance de distrito y finca: orden de la API, sin grupos sin dato', () => {
    const rows = progressRows([
      { valor: 'Sur', total: 1, completadas: 1, avance: 1 },
      { valor: 'Norte', total: 4, completadas: 1, avance: 0.25 },
      { valor: null, total: 2, completadas: 0, avance: 0 },
    ])
    expect(rows).toEqual([
      { valor: 'Sur', nombre: 'Sur', avance: 1, completadas: 1, total: 1 },
      { valor: 'Norte', nombre: 'Norte', avance: 0.25, completadas: 1, total: 4 },
    ])
  })

  it('opciones del filtro Área: cada departamento y sus áreas', () => {
    const opts = areaOptions([
      { departamento: { id: 2, codigo: 'RH', nombre: 'Recursos Humanos', tipo: 'areas' }, areas: [] },
      { departamento: { id: 5, codigo: 'INF', nombre: 'Infraestructura', tipo: 'areas' }, areas: ['Contraloría', 'Ingeniería'] },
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

  it('cumplimiento a la fecha: «—» sin acciones; Infraestructura 12 de 166 → 7 %', () => {
    expect(formatRatio(null)).toBe('—')
    expect(formatRatio(12 / 166)).toBe('7 %')
    expect(formatRatio(0)).toBe('0 %')
  })

  it('filtros de cada tablero (ajustes del cliente, 2026-11-29): nunca Estado ni Condición como lista', () => {
    expect(filterSelects('areas', 'general')).toEqual([])
    expect(filterSelects('infraestructura', 'general')).toEqual(['distrito', 'finca', 'categoria', 'prioridad'])
    expect(filterSelects('areas', 'plan')).toEqual(['area'])
    expect(filterSelects('infraestructura', 'plan')).toEqual(['area', 'distrito', 'finca', 'categoria', 'prioridad'])
  })

  it('un enlace con filtros que el tablero no ofrece no los aplica; estado y condición (de las tarjetas) sí', () => {
    const f = {
      distrito: 'Norte',
      finca: 'Uno',
      categoria: 'Obra',
      area: 'Taller',
      prioridad: 'alta',
      estado: 'completada',
      condicion: 'vencida',
      areas: ['5'],
    }
    expect(sanitizeFilters(f, 'areas', 'general')).toEqual({ estado: 'completada', condicion: 'vencida', areas: ['5'] })
    expect(sanitizeFilters(f, 'infraestructura', 'general')).toEqual({ ...f, area: undefined })
    expect(sanitizeFilters(f, 'areas', 'plan')).toEqual({ area: 'Taller', estado: 'completada', condicion: 'vencida' })
    expect(sanitizeFilters(f, 'infraestructura', 'plan')).toEqual({ ...f, areas: undefined })
  })

  it('barras por departamento (Áreas): % completadas sobre el total, sin departamentos vacíos', () => {
    const row = (id: number, nombre: string, total: number, completadas: number) => ({
      departamento: { id, codigo: nombre.slice(0, 3), nombre, tipo: 'areas' as const },
      indicadores: { total, completadas },
    })
    const groups = departmentGroups([row(1, 'RH', 4, 1), row(2, 'SSO', 2, 2), row(3, 'RSE', 0, 0), row(4, 'Agronomía', 8, 2)])
    expect(groups).toEqual([
      { valor: '2', nombre: 'SSO', total: 2, completadas: 2, avance: 1 },
      { valor: '4', nombre: 'Agronomía', total: 8, completadas: 2, avance: 0.25 },
      { valor: '1', nombre: 'RH', total: 4, completadas: 1, avance: 0.25 },
    ])
    expect(progressRows(groups).map((r) => [r.valor, r.nombre])).toEqual([
      ['2', 'SSO'],
      ['4', 'Agronomía'],
      ['1', 'RH'],
    ])
    expect(groupBars(groups).rows[0]).toMatchObject({ valor: '2', nombre: 'SSO', Completadas: 2, Pendientes: 0 })
    // Homónimos (el nombre no es único): llevan su código para no fundirse en una barra
    const twins = departmentGroups([row(7, 'Taller', 2, 1), { ...row(8, 'Taller', 2, 0), departamento: { id: 8, codigo: 'TL2', nombre: 'Taller', tipo: 'areas' as const } }])
    expect(twins.map((g) => g.nombre)).toEqual(['Tal · Taller', 'TL2 · Taller'])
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
    const dep = (id: number, nombre: string) => ({ departamento: { id, codigo: `D${id}`, nombre, tipo: 'areas' as const }, areas: [] })
    const base = { departamento: null, alcances: [dep(1, 'Uno'), dep(2, 'Dos')] }
    expect(scopeTitle({ ...base, alcance: 'planta' })).toBe('Toda la planta')
    expect(scopeTitle({ ...base, alcance: 'departamentos' })).toBe('Mis departamentos')
    expect(scopeTitle({ ...base, alcance: 'departamentos', alcances: [dep(2, 'Dos')] })).toBe('Dos')
    expect(scopeTitle({ ...base, alcance: 'planta', alcances: [dep(2, 'Dos')] })).toBe('Toda la planta')
    expect(
      scopeTitle({ alcance: 'departamento', departamento: { id: 3, codigo: 'D3', nombre: 'Tres', tipo: 'areas' }, alcances: [] }),
    ).toBe('Tres')
  })

  it('el filtro Área se oculta con un solo departamento sin áreas', () => {
    const d = { id: 1, codigo: 'RH', nombre: 'RH', tipo: 'areas' as const }
    expect(showAreaFilter([{ departamento: d, areas: [] }])).toBe(false)
    expect(showAreaFilter([{ departamento: d, areas: ['Ing'] }])).toBe(true)
    expect(showAreaFilter([{ departamento: d, areas: [] }, { departamento: { ...d, id: 2 }, areas: [] }])).toBe(true)
    expect(showAreaFilter([])).toBe(false)
  })
})
