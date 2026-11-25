import { afterEach, describe, expect, it } from 'vitest'

import { previewPriorityDates, validDays } from './importDates'

const ZONES = ['UTC', 'America/Bogota', 'America/Mexico_City']
const original = process.env.TZ
afterEach(() => {
  process.env.TZ = original
})

const DAYS = { alta: 30, media: 60, baja: 90 }
const rows = [
  { fila: 14, prioridad: 'alta', fecha_limite: null, sin_fecha: true },
  { fila: 15, prioridad: 'media', fecha_limite: null, sin_fecha: true },
  { fila: 16, prioridad: 'baja', fecha_limite: null, sin_fecha: true },
  { fila: 17, prioridad: 'alta', fecha_limite: '2027-02-01', sin_fecha: false },
]

describe.each(ZONES)('fechas por prioridad (TZ=%s)', (tz) => {
  it('hoy + días con tope en la fecha de finalización', () => {
    process.env.TZ = tz
    const r = previewPriorityDates(rows, { hoy: '2026-11-25', fin: '2027-01-22', dias: DAYS })
    expect([...r.fechas.entries()]).toEqual([
      [14, '2026-12-25'],
      [15, '2027-01-22'],
      [16, '2027-01-22'],
    ])
    expect([r.calculadas, r.ajustadas, r.propiasDespues]).toEqual([3, 2, 1])
  })

  it('justo en la fecha de finalización no cuenta como ajustada', () => {
    process.env.TZ = tz
    const r = previewPriorityDates(rows.slice(0, 1), { hoy: '2026-11-25', fin: '2026-12-25', dias: DAYS })
    expect(r.fechas.get(14)).toBe('2026-12-25')
    expect(r.ajustadas).toBe(0)
  })
})

describe('validDays', () => {
  it('enteros entre 1 y 365', () => {
    expect(validDays(DAYS)).toBe(true)
    expect(validDays({ ...DAYS, alta: 0 })).toBe(false)
    expect(validDays({ ...DAYS, baja: 366 })).toBe(false)
    expect(validDays({ ...DAYS, media: 1.5 })).toBe(false)
  })
})
