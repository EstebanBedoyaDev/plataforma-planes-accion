import { describe, expect, it } from 'vitest'

import { conditionSlices, countdownText, filtersQuery, groupBars, matchesFilters, weeklyPoints } from './dashboard'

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
    expect(countdownText({ fecha: '2026-10-20', dias: 9, urgente: true })).toBe('Faltan 9 días')
    expect(countdownText({ fecha: '2026-10-20', dias: 1, urgente: true })).toBe('Falta 1 día')
    expect(countdownText({ fecha: '2026-10-20', dias: 0, urgente: true })).toBe('Finaliza hoy')
    expect(countdownText({ fecha: '2026-10-20', dias: -3, urgente: true })).toBe('Finalizó hace 3 días')
  })

  it('la lista del plan usa los mismos filtros', () => {
    const a = { distrito: 'Norte', finca: null, categoria: 'Techos', prioridad: 'alta', condicion: 'vencida' }
    expect(matchesFilters(a, {})).toBe(true)
    expect(matchesFilters(a, { distrito: 'Norte', condicion: 'vencida' })).toBe(true)
    expect(matchesFilters(a, { finca: 'Uno' })).toBe(false)
  })
})
