import { describe, expect, it } from 'vitest'

import {
  conditionSlices,
  type Countdown,
  countdownText,
  dayOfPlanText,
  filtersQuery,
  groupBars,
  matchesFilters,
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
  })

  it('dona: solo condiciones con acciones, orden y color fijos (el color sigue a la condición)', () => {
    const a = conditionSlices({ cumplida: 2, vencida: 1 })
    const b = conditionSlices({ vencida: 5 })
    expect(a.map((s) => [s.name, s.value])).toEqual([
      ['Vencida', 1],
      ['Cumplida', 2],
    ])
    expect(b[0].color).toBe(a[0].color)
    // mismos colores que las etiquetas de condición (CONDITION_COLOR), no una paleta propia
    expect(a.map((s) => s.color)).toEqual(['red.6', 'teal.6'])
    expect(a[0].cssVar).toBe('var(--mantine-color-red-6)')
  })

  it('barras apiladas con "Sin dato" y tope de grupos', () => {
    const groups = Array.from({ length: 14 }, (_, i) => ({
      valor: i === 0 ? null : `G${i}`,
      total: 3,
      completadas: 1,
      avance: 1 / 3,
    }))
    const { rows, hidden } = groupBars(groups)
    expect(rows).toHaveLength(12)
    expect(hidden).toBe(2)
    expect(rows[0]).toEqual({ valor: null, nombre: 'Sin dato', Completadas: 1, Pendientes: 2, avance: 1 / 3 })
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
    const a = { distrito: 'Norte', finca: null, categoria: 'Techos', prioridad: 'alta', condicion: 'vencida' }
    expect(matchesFilters(a, {})).toBe(true)
    expect(matchesFilters(a, { distrito: 'Norte', condicion: 'vencida' })).toBe(true)
    expect(matchesFilters(a, { finca: 'Uno' })).toBe(false)
  })

  it('día del plan', () => {
    expect(dayOfPlanText(cd())).toBe('Día 41 de 50')
    expect(dayOfPlanText(cd({ dia: 0 }))).toBe('Aún no empieza · 50 días en total')
    expect(dayOfPlanText(cd({ dia: null, total_dias: null, inicio: null }))).toBeNull()
  })
})
