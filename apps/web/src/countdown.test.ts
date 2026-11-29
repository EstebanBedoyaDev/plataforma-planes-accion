import { describe, expect, it } from 'vitest'

import { splitRemaining } from './countdown'

// Fin = 10/11/2026 23:59:59 en la planta (UTC−6) = 11/11 05:59:59 UTC (lo entrega la API). Solo se restan instantes:
// el resultado no depende de la zona del navegador (CI repite con TZ en UTC−5 y UTC−6).
const FIN = '2026-11-11T05:59:59Z'
const at = (iso: string) => Date.parse(iso)

describe('cuenta regresiva', () => {
  it('días, horas, minutos y segundos', () => {
    expect(splitRemaining(FIN, at('2026-11-09T02:55:54Z'))).toEqual({
      dias: 2,
      horas: 3,
      minutos: 4,
      segundos: 5,
      terminado: false,
    })
  })

  it('último segundo', () => {
    expect(splitRemaining(FIN, at('2026-11-11T05:59:58Z'))).toEqual({
      dias: 0,
      horas: 0,
      minutos: 0,
      segundos: 1,
      terminado: false,
    })
  })

  it('al llegar o después: terminado, sin negativos', () => {
    const zero = { dias: 0, horas: 0, minutos: 0, segundos: 0, terminado: true }
    expect(splitRemaining(FIN, at(FIN))).toEqual(zero)
    expect(splitRemaining(FIN, at('2026-12-01T00:00:00Z'))).toEqual(zero)
  })

  it('fracciones de segundo hacia arriba (no se ve 0 mientras quede algo)', () => {
    expect(splitRemaining(FIN, at('2026-11-11T05:59:58.400Z')).segundos).toBe(1)
  })
})
