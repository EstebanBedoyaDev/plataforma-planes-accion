import { describe, expect, it } from 'vitest'

import type { CalendarEntry } from './calendarEvents'
import { entryCards, formatToday, upcomingDue } from './home'

const summary = {
  por_estado: { pendiente: 4, en_progreso: 3, en_revision: 1, completada: 5, cancelada: 2 },
  por_condicion: { vencida: 2, por_vencer: 3, al_dia: 3, cumplida: 4, cumplida_tarde: 1, cancelada: 2 },
  indicadores: { total: 13 },
  en_proceso: 4,
}

describe('tarjetas de entrada del inicio', () => {
  it('cuentan el alcance y llevan el filtro de su vista', () => {
    expect(entryCards(summary).map((c) => [c.label, c.value, c.filter])).toEqual([
      ['N.º de actividades', 13, {}],
      ['Completadas', 5, { estado: 'completada' }],
      ['En proceso', 4, { estado: 'en_proceso' }],
      ['Sin empezar', 4, { estado: 'pendiente' }],
      ['Atrasadas', 2, { condicion: 'vencida' }],
    ])
  })

  it('sin datos, ceros', () => {
    expect(entryCards({ por_estado: {}, por_condicion: {}, indicadores: { total: 0 }, en_proceso: 0 }).every((c) => c.value === 0)).toBe(
      true,
    )
  })
})

const entry = (over: Partial<CalendarEntry>): CalendarEntry => ({
  accion_id: 1,
  plan_id: 1,
  plan_titulo: 'Plan',
  departamento: { id: 1, codigo: 'RH', nombre: 'Recursos Humanos', tipo: 'areas' },
  seq: 1,
  accion: 'Acción',
  fecha_limite: '2026-11-28',
  estado: 'pendiente',
  condicion: 'por_vencer',
  dias_restantes: 0,
  responsable: null,
  ...over,
})

describe('próximos vencimientos', () => {
  it('abiertas de hoy a 7 días, por fecha, como máximo 10', () => {
    const entries = [
      entry({ accion_id: 1, fecha_limite: '2026-12-05' }), // hoy + 7: entra
      entry({ accion_id: 2, fecha_limite: '2026-12-06' }), // hoy + 8: no
      entry({ accion_id: 3, fecha_limite: '2026-11-27', condicion: 'vencida' }), // ayer: no
      entry({ accion_id: 4, fecha_limite: '2026-11-28', estado: 'completada' }), // cerrada: no
      entry({ accion_id: 5, fecha_limite: '2026-11-28', estado: 'cancelada' }),
      entry({ accion_id: 6, fecha_limite: '2026-11-28', plan_id: 2, seq: 1 }),
      entry({ accion_id: 7, fecha_limite: '2026-11-28', plan_id: 1, seq: 9 }),
    ]
    expect(upcomingDue(entries, '2026-11-28').map((e) => e.accion_id)).toEqual([7, 6, 1])
    const many = Array.from({ length: 15 }, (_, i) => entry({ accion_id: i + 1, seq: i + 1 }))
    expect(upcomingDue(many, '2026-11-28')).toHaveLength(10)
  })
})

describe('fecha de hoy', () => {
  it('con el día de la semana, sin usar la zona del navegador', () => {
    expect(formatToday('2026-11-28')).toBe('Hoy, sábado 28 de noviembre de 2026')
    expect(formatToday('2026-11-30')).toBe('Hoy, lunes 30 de noviembre de 2026')
  })
})
