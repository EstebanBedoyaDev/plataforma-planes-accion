import { afterEach, describe, expect, it } from 'vitest'

import { daysBetween, mondayOf, nextMonthStart, partsOf, toDay, toIso, weekday } from './dates'

// La zona del navegador no debe cambiar nada: UTC, UTC-5 (Bogotá, Lima) y UTC-6 (Ciudad de México, Guatemala).
const ZONES = ['UTC', 'America/Bogota', 'America/Mexico_City']
const original = process.env.TZ
afterEach(() => {
  process.env.TZ = original
})

describe.each(ZONES)('fechas como días enteros (TZ=%s)', (zone) => {
  it('ida y vuelta sin correrse un día', () => {
    process.env.TZ = zone
    for (const iso of ['2026-10-11', '2026-01-01', '2026-12-31', '2028-02-29', '1970-01-01']) {
      expect(toIso(toDay(iso))).toBe(iso)
    }
    expect(toDay('2026-10-12') - toDay('2026-10-11')).toBe(1)
    expect(toDay('2027-01-01') - toDay('2026-12-31')).toBe(1)
    expect(toDay('2028-03-01') - toDay('2028-02-28')).toBe(2) // bisiesto
  })

  it('semana desde el lunes', () => {
    process.env.TZ = zone
    expect(weekday(toDay('2026-10-12'))).toBe(0) // lunes
    expect(weekday(toDay('2026-10-11'))).toBe(6) // domingo
    expect(toIso(mondayOf(toDay('2026-10-11')))).toBe('2026-10-05')
    expect(toIso(mondayOf(toDay('2026-10-12')))).toBe('2026-10-12')
    expect(toIso(mondayOf(toDay('2027-01-01')))).toBe('2026-12-28') // cruza el año
  })

  it('partes y mes siguiente', () => {
    process.env.TZ = zone
    expect(partsOf(toDay('2026-10-01'))).toEqual({ year: 2026, month: 9, date: 1 })
    expect(toIso(nextMonthStart(toDay('2026-12-15')))).toBe('2027-01-01')
    expect(toIso(nextMonthStart(toDay('2028-02-29')))).toBe('2028-03-01')
  })
})

describe('daysBetween', () => {
  it('días enteros, sin zona del navegador', () => {
    expect(daysBetween('2026-11-28', '2027-01-22')).toBe(55)
    expect(daysBetween('2026-11-28', '2026-11-28')).toBe(0)
    expect(daysBetween('2026-11-28', '2026-11-26')).toBe(-2)
  })
})
