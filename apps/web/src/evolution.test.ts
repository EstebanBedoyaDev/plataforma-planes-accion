import { describe, expect, it } from 'vitest'

import {
  type EvolutionPoint,
  evolutionNote,
  evolutionRows,
  evolutionTooltipTitle,
  hasHistory,
  SERIES,
} from './evolution'

const pt = (over: Partial<EvolutionPoint> = {}): EvolutionPoint => ({
  fecha: '2026-10-10',
  dia_plan: 3,
  total: 4,
  cumplimiento: 0.25,
  avance_reportado: 0.4125,
  esperado: 0.333,
  ...over,
})

describe('evolutionRows', () => {
  it('convierte razones a porcentajes redondeados, con etiqueta dd/mm', () => {
    expect(evolutionRows([pt()])).toEqual([
      {
        fecha: '2026-10-10',
        etiqueta: '10/10',
        dia_plan: 3,
        [SERIES.cumplimiento]: 25,
        [SERIES.avance]: 41.3,
        [SERIES.esperado]: 33.3,
      },
    ])
  })

  it('sin acciones ese día deja huecos (null), nunca 0 %', () => {
    const [r] = evolutionRows([pt({ total: 0, cumplimiento: null, avance_reportado: null, esperado: null })])
    expect([r[SERIES.cumplimiento], r[SERIES.avance], r[SERIES.esperado]]).toEqual([null, null, null])
  })
})

describe('evolutionTooltipTitle', () => {
  it('fecha completa y día del plan', () => {
    expect(evolutionTooltipTitle('2026-10-10', 3)).toBe('10/10/2026 · Día 3 del plan')
  })
  it('antes del inicio del plan, solo la fecha', () => {
    expect(evolutionTooltipTitle('2026-10-01', null)).toBe('01/10/2026')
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
