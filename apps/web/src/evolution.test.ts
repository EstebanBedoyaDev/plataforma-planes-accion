import { describe, expect, it } from 'vitest'

import { type EvolutionPoint, evolutionNote, formatDelta, hasHistory, weekTitle, weeklyBars } from './evolution'

const pt = (over: Partial<EvolutionPoint> = {}): EvolutionPoint => ({
  fecha: '2026-10-10',
  dia_plan: 3,
  total: 4,
  cumplimiento: 0.25,
  avance_reportado: 0.4125,
  esperado: 0.333,
  ...over,
})

describe('weeklyBars', () => {
  // 2026-11-30 es lunes; 2026-12-13 (hoy) es domingo; 2026-12-14, lunes
  const day = (fecha: string, cumplimiento: number | null) => pt({ fecha, cumplimiento })

  it('una barra por semana con el valor del último día; la de hoy, «en curso», con el valor de hoy', () => {
    const bars = weeklyBars(
      [
        day('2026-11-27', 0.1), // viernes: semana del 23/11
        day('2026-11-29', 0.12), // domingo: cierre de esa semana
        day('2026-11-30', 0.2),
        day('2026-12-06', 0.25),
        day('2026-12-07', 0.26),
        day('2026-12-10', 0.3), // hoy, jueves
      ],
      '2026-12-10',
    )
    expect(bars.map((b) => [b.lunes, b.domingo, b.etiqueta, b.cumplimiento, b.delta, b.enCurso])).toEqual([
      ['2026-11-23', '2026-11-29', '23/11', 12, null, false],
      ['2026-11-30', '2026-12-06', '30/11', 25, 13, false],
      ['2026-12-07', '2026-12-13', '07/12', 30, 5, true],
    ])
  })

  it('domingo y lunes caen en semanas distintas; el cambio de año no rompe la semana', () => {
    const bars = weeklyBars([day('2026-12-27', 0.5), day('2026-12-28', 0.5), day('2027-01-03', 0.55)], '2027-01-03')
    expect(bars.map((b) => [b.lunes, b.domingo, b.cumplimiento, b.delta, b.enCurso])).toEqual([
      ['2026-12-21', '2026-12-27', 50, null, false],
      ['2026-12-28', '2027-01-03', 55, 5, true],
    ])
  })

  it('sin la semana anterior o sin base, no hay diferencia; nunca 0 % por falta de acciones', () => {
    const bars = weeklyBars(
      [day('2026-11-02', 0.1), day('2026-11-16', 0.2), day('2026-11-23', null), day('2026-11-30', 0.3)],
      '2026-11-30',
    )
    expect(bars.map((b) => [b.cumplimiento, b.delta])).toEqual([
      [10, null],
      [20, null], // falta la semana del 09/11
      [null, null],
      [30, null], // la anterior no tiene base
    ])
  })

  it('un solo punto (hoy): una barra en curso; el orden de la serie no importa', () => {
    expect(weeklyBars([day('2026-12-10', 0.4)], '2026-12-10')).toEqual([
      { lunes: '2026-12-07', domingo: '2026-12-13', etiqueta: '07/12', cumplimiento: 40, delta: null, enCurso: true },
    ])
    const a = weeklyBars([day('2026-12-01', 0.1), day('2026-12-08', 0.2)], '2026-12-08')
    const b = weeklyBars([day('2026-12-08', 0.2), day('2026-12-01', 0.1)], '2026-12-08')
    expect(a).toEqual(b)
  })

  it('una semana cerrada toma su último día con dato; la de hoy, el valor de hoy aunque no tenga base', () => {
    const bars = weeklyBars(
      [day('2026-12-04', 0.3), day('2026-12-06', null), day('2026-12-07', 0.4), day('2026-12-08', null)],
      '2026-12-08',
    )
    expect(bars.map((b) => [b.lunes, b.cumplimiento, b.enCurso])).toEqual([
      ['2026-11-30', 30, false],
      ['2026-12-07', null, true],
    ])
  })

  it('hoy domingo: esa semana va en curso; hoy lunes: la del domingo anterior queda cerrada', () => {
    const series = [day('2026-12-06', 0.2), day('2026-12-07', 0.25), day('2026-12-13', 0.3)]
    const sunday = weeklyBars(series, '2026-12-13')
    expect(sunday.map((b) => [b.lunes, b.enCurso])).toEqual([
      ['2026-11-30', false],
      ['2026-12-07', true],
    ])
    const monday = weeklyBars([...series, day('2026-12-14', 0.31)], '2026-12-14')
    expect(monday.map((b) => [b.lunes, b.cumplimiento, b.delta, b.enCurso])).toEqual([
      ['2026-11-30', 20, null, false],
      ['2026-12-07', 30, 10, false],
      ['2026-12-14', 31, 1, true],
    ])
  })

  it('redondea la diferencia a un decimal', () => {
    const bars = weeklyBars([day('2026-11-30', 0.2011), day('2026-12-07', 0.2333)], '2026-12-07')
    expect(bars[1].delta).toBe(3.2)
  })
})

describe('formatDelta y weekTitle', () => {
  it('signo, decimales y sin cambio', () => {
    expect(formatDelta(3.2)).toBe('+3,2 pts')
    expect(formatDelta(-1.5)).toBe('−1,5 pts')
    expect(formatDelta(0)).toBe('sin cambio')
    expect(formatDelta(null)).toBeNull()
  })
  it('título de la semana', () => {
    const [b] = weeklyBars([pt({ fecha: '2026-12-10' })], '2026-12-10')
    expect(weekTitle(b)).toBe('Semana del 07/12 al 13/12 (en curso)')
    expect(weekTitle({ ...b, enCurso: false })).toBe('Semana del 07/12 al 13/12')
  })
})

describe('hasHistory', () => {
  it('con solo el punto de hoy no hay historia', () => {
    expect(hasHistory([pt()])).toBe(false)
    expect(hasHistory([pt(), pt({ fecha: '2026-10-11' })])).toBe(true)
  })
})

describe('evolutionNote', () => {
  it('avisa si estado o condición están activos', () => {
    expect(evolutionNote([], true)).toBeNull()
    expect(evolutionNote(['estado'], true)).toBe('El filtro de estado no se aplica a la evolución.')
    expect(evolutionNote(['estado', 'condicion'], true)).toBe(
      'Los filtros de estado y condición no se aplican a la evolución.',
    )
  })
  it('con un filtro ignorado y la historia incompleta, dice ambas cosas', () => {
    expect(evolutionNote(['condicion'], false)).toBe(
      'El filtro de condición no se aplica a la evolución. Algunas acciones no tienen historia anterior: la ' +
        'evolución empieza el primer día con datos de todas.',
    )
  })
  it('avisa si la historia empieza después de la creación de alguna acción', () => {
    expect(evolutionNote([], false)).toBe(
      'Algunas acciones no tienen historia anterior: la evolución empieza el primer día con datos de todas.',
    )
  })
})
