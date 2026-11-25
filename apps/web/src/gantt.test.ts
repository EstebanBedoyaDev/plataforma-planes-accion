import { afterEach, describe, expect, it } from 'vitest'

import { toDay, toIso } from './dates'
import { buildScale, barOf, type GanttAction, rowLabel } from './gantt'

const ZONES = ['UTC', 'America/Bogota', 'America/Mexico_City']
const original = process.env.TZ
afterEach(() => {
  process.env.TZ = original
})

function act(over: Partial<GanttAction> = {}): GanttAction {
  return {
    seq: 1,
    accion: 'Actualizar el procedimiento',
    responsable: { nombre: 'Persona Ficticia' },
    fecha_inicio: '2026-10-05',
    fecha_limite: '2026-10-14',
    fecha_limite_original: '2026-10-14',
    fecha_cierre: null,
    estado: 'en_progreso',
    condicion: 'al_dia',
    dias_restantes: 3,
    avance: null,
    ...over,
  }
}

const HOY = '2026-10-11' // domingo

describe.each(ZONES)('escala del cronograma (TZ=%s)', (zone) => {
  it('empieza en lunes y cubre semanas completas con margen', () => {
    process.env.TZ = zone
    const s = buildScale([act()], HOY, 7)!
    // 2026-10-05 − 7 = 2026-09-28 (lunes); 2026-10-14 + 7 = 2026-10-21 → semana hasta el domingo 25
    expect(toIso(s.startDay)).toBe('2026-09-28')
    expect(s.days).toBe(28)
    expect(s.weeks.map((w) => w.label)).toEqual(['28', '5', '12', '19'])
    expect(s.weeks.map((w) => w.offset)).toEqual([0, 7, 14, 21])
  })

  it('meses con su largo en días (cabecera)', () => {
    process.env.TZ = zone
    const s = buildScale([act()], HOY, 7)!
    expect(s.months).toEqual([
      { offset: 0, length: 3, label: 'septiembre 2026', shortLabel: 'sep 2026' },
      { offset: 3, length: 25, label: 'octubre 2026', shortLabel: 'oct 2026' },
    ])
  })

  it('cruza el año', () => {
    process.env.TZ = zone
    const a = act({ fecha_inicio: '2026-12-20', fecha_limite: '2027-01-10', fecha_limite_original: '2027-01-10' })
    const s = buildScale([a], HOY, 0)!
    expect(s.months.map((m) => m.label)).toEqual(['diciembre 2026', 'enero 2027'])
    expect(s.months.map((m) => m.shortLabel)).toEqual(['dic 2026', 'ene 2027'])
    expect(s.months.reduce((n, m) => n + m.length, 0)).toBe(s.days)
  })

  it('"Hoy" cae en su día exacto, no en el lunes de su semana', () => {
    process.env.TZ = zone
    const s = buildScale([act()], HOY, 7)!
    expect(s.todayOffset).toBe(toDay(HOY) - toDay('2026-09-28')) // 13: domingo de la segunda semana
    expect(s.todayOffset! % 7).toBe(6)
  })

  it('"Hoy" fuera del cronograma → null', () => {
    process.env.TZ = zone
    expect(buildScale([act()], '2027-03-01', 7)!.todayOffset).toBeNull()
    expect(buildScale([act()], '2026-09-27', 7)!.todayOffset).toBeNull() // el día antes del inicio
  })

  it('incluye la fecha límite original y el cierre en el rango', () => {
    process.env.TZ = zone
    const s = buildScale(
      [act({ fecha_limite: '2026-10-14', fecha_limite_original: '2026-11-30', fecha_cierre: '2026-12-02' })],
      HOY,
      0,
    )!
    expect(toIso(s.startDay + s.days - 1)).toBe('2026-12-06') // domingo de la semana del cierre
  })

  it('plan sin acciones → null', () => {
    expect(buildScale([], HOY)).toBeNull()
  })
})

describe.each(ZONES)('barras con precisión de día (TZ=%s)', (zone) => {
  it('una barra que termina un miércoles no ocupa la semana completa', () => {
    process.env.TZ = zone
    // lunes 05 → miércoles 14: 10 días, no 14
    const a = act({ fecha_inicio: '2026-10-05', fecha_limite: '2026-10-14', fecha_limite_original: '2026-10-14' })
    const s = buildScale([a], HOY, 7)!
    const b = barOf(a, s)
    expect(b.kind).toBe('bar')
    expect(b.offset).toBe(7) // lunes 05
    expect(b.length).toBe(10)
    expect((b.offset + b.length) % 7).toBe(3) // termina tras el miércoles: no llega al domingo
  })

  it('barra de un día', () => {
    process.env.TZ = zone
    const a = act({ fecha_inicio: '2026-10-14', fecha_limite: '2026-10-14' })
    const b = barOf(a, buildScale([a], HOY)!)
    expect(b.length).toBe(1)
  })

  it('sin fecha de inicio → hito en la fecha límite', () => {
    process.env.TZ = zone
    const a = act({ fecha_inicio: null, fecha_limite: '2026-10-14', fecha_limite_original: '2026-10-14', avance: 50 })
    const s = buildScale([a], HOY, 7)!
    expect(toIso(s.startDay)).toBe('2026-10-05') // 14 − 7 = 07 → lunes 05
    expect(barOf(a, s)).toMatchObject({ kind: 'milestone', offset: 9, length: 1, progressLength: null })
  })

  it('29 de febrero en año bisiesto', () => {
    process.env.TZ = zone
    const a = act({ fecha_inicio: '2028-02-28', fecha_limite: '2028-03-01', fecha_limite_original: '2028-03-01' })
    expect(barOf(a, buildScale([a], HOY)!).length).toBe(3)
  })

  it('reprogramada: marca en la fecha original; cerrada tarde: marca en el cierre', () => {
    process.env.TZ = zone
    const a = act({
      fecha_inicio: '2026-10-05',
      fecha_limite: '2026-10-21',
      fecha_limite_original: '2026-10-14',
      fecha_cierre: '2026-10-23',
      estado: 'completada',
    })
    const s = buildScale([a], HOY, 7)!
    const b = barOf(a, s)
    expect(b.originalDueOffset).toBe(toDay('2026-10-14') - s.startDay)
    expect(b.closeOffset).toBe(toDay('2026-10-23') - s.startDay)
    expect(b.closeOffset!).toBeGreaterThan(b.offset + b.length - 1) // después del límite
    expect(barOf(act(), s).originalDueOffset).toBeNull()
  })

  it('avance proporcional dentro de la barra', () => {
    process.env.TZ = zone
    const s = buildScale([act()], HOY)!
    expect(barOf(act({ avance: 0 }), s).progressLength).toBe(0)
    expect(barOf(act({ avance: 50 }), s).progressLength).toBe(5)
    expect(barOf(act({ avance: 100 }), s).progressLength).toBe(10)
    expect(barOf(act({ avance: null }), s).progressLength).toBeNull()
  })

  it('cancelada', () => {
    process.env.TZ = zone
    const a = act({ estado: 'cancelada', condicion: 'cancelada' })
    expect(barOf(a, buildScale([a], HOY)!).cancelled).toBe(true)
  })
})

describe('texto accesible de la fila', () => {
  it('dice fechas y condición', () => {
    const text = rowLabel(
      act({
        fecha_limite: '2026-10-21',
        fecha_limite_original: '2026-10-14',
        condicion: 'vencida',
        dias_restantes: -3,
        avance: 40,
      }),
    )
    expect(text).toContain('Acción n.º 1: Actualizar el procedimiento')
    expect(text).toContain('Inicio 05/10/2026')
    expect(text).toContain('Fecha límite 21/10/2026 (reprogramada; la original era 14/10/2026)')
    expect(text).toContain('Condición: Vencida hace 3 días')
    expect(text).toContain('Avance 40 %')
  })

  it('sin inicio ni responsable', () => {
    const text = rowLabel(
      act({ fecha_inicio: null, responsable: null, fecha_cierre: '2026-10-10', condicion: 'cumplida' }),
    )
    expect(text).toContain('Sin fecha de inicio')
    expect(text).toContain('Responsable: sin asignar')
    expect(text).toContain('Completada el 10/10/2026')
    expect(text).toContain('Condición: Cumplida')
  })
})

describe('plan grande (fase 8, ~165 acciones de Infraestructura)', () => {
  it('escala y barras para 200 acciones dentro del rango, sin desbordes', () => {
    const acts = Array.from({ length: 200 }, (_, i) =>
      act({
        seq: i + 1,
        fecha_inicio: '2026-11-25',
        fecha_limite: toIso(toDay('2026-11-25') + 30 + (i % 60)),
        fecha_limite_original: toIso(toDay('2026-11-25') + 30 + (i % 60)),
      }),
    )
    const s = buildScale(acts, '2026-11-25', 7)!
    const bars = acts.map((a) => barOf(a, s))
    expect(bars).toHaveLength(200)
    expect(bars.every((b) => b.kind === 'bar' && b.offset >= 0 && b.offset + b.length <= s.days)).toBe(true)
  })
})
