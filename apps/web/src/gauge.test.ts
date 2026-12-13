import { describe, expect, it } from 'vitest'

import { arcPath, bandOf, GAUGE_BANDS, gaugeArcs, needleAngle, pointAt } from './gauge'

describe('bandOf: cortes rojo < 50 %, amarillo 50–79 %, verde ≥ 80 %', () => {
  it.each([
    [0, 'rojo'],
    [0.494, 'rojo'],
    [0.495, 'amarillo'], // se ve «50 %»: amarillo, como dice el número
    [0.5, 'amarillo'],
    [0.794, 'amarillo'],
    [0.795, 'verde'], // 159 de 200 se ve «80 %»: verde
    [0.8, 'verde'],
    [1, 'verde'],
    [1.2, 'verde'],
    [-0.1, 'rojo'],
  ])('%s → %s', (ratio, color) => {
    expect(bandOf(ratio)).toBe(color)
  })

  it('sin acciones (null) no tiene banda', () => {
    expect(bandOf(null)).toBeNull()
    expect(bandOf(Number.NaN)).toBeNull()
  })

  it('los cortes salen de una sola constante', () => {
    expect(GAUGE_BANDS.map((b) => b.hasta)).toEqual([0.5, 0.8, 1])
  })
})

describe('needleAngle', () => {
  it('0 % a la izquierda, 50 % arriba, 100 % a la derecha, con tope', () => {
    expect(needleAngle(0)).toBe(-90)
    expect(needleAngle(0.5)).toBe(0)
    expect(needleAngle(1)).toBe(90)
    expect(needleAngle(0.25)).toBe(-45)
    expect(needleAngle(1.5)).toBe(90)
    expect(needleAngle(-1)).toBe(-90)
  })
})

describe('arcos', () => {
  it('puntos del semicírculo con el centro abajo', () => {
    expect(pointAt(100, 100, 80, 0)).toEqual({ x: 20, y: 100 })
    expect(pointAt(100, 100, 80, 0.5)).toEqual({ x: 100, y: 20 })
    expect(pointAt(100, 100, 80, 1)).toEqual({ x: 180, y: 100 })
  })

  it('trazo SVG por arriba, de izquierda a derecha', () => {
    expect(arcPath(100, 100, 80, 0, 1)).toBe('M 20 100 A 80 80 0 0 1 180 100')
  })

  it('las bandas cubren 0..1 sin huecos', () => {
    const arcs = gaugeArcs()
    expect(arcs[0].from).toBe(0)
    expect(arcs[arcs.length - 1].to).toBe(1)
    for (let i = 1; i < arcs.length; i++) expect(arcs[i].from).toBe(arcs[i - 1].to)
    expect(arcs.map((a) => a.color)).toEqual(['rojo', 'amarillo', 'verde'])
  })
})
