import { describe, expect, it } from 'vitest'

import type { CalendarEntry } from './calendarEvents'
import type { EvolutionPoint } from './evolution'
import { actionRef, entryCards, formatToday, heroLink, heroUnit, roleChip, upcomingDue, weekDeltaText } from './home'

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

const dept = (codigo: string, rol: 'jefe' | 'responsable' | 'consulta') => ({ id: 1, codigo, nombre: codigo, rol })

describe('chip de rol del encabezado', () => {
  it('rol global con su etiqueta', () => {
    expect(roleChip({ rol_global: 'coordinador_planta', departamentos: [] })).toBe('Aprobador')
    expect(roleChip({ rol_global: 'gerencia', departamentos: [] })).toBe('Gerencia')
  })
  it('usuario: su rol de departamento más alto, con los códigos', () => {
    expect(roleChip({ rol_global: 'usuario', departamentos: [dept('RH', 'responsable'), dept('SSO', 'jefe')] })).toBe(
      'Jefe de departamento · SSO',
    )
    expect(roleChip({ rol_global: 'usuario', departamentos: [dept('RH', 'responsable'), dept('CAL', 'responsable')] })).toBe(
      'Responsable · RH, CAL',
    )
    expect(roleChip({ rol_global: 'usuario', departamentos: [dept('CAL', 'consulta')] })).toBe('Consulta · CAL')
    expect(roleChip({ rol_global: 'usuario', departamentos: [] })).toBe('Usuario')
    expect(roleChip({ rol_global: 'admin', departamentos: [] })).toBe('Administrador')
  })
})

const pt = (fecha: string, cumplimiento: number | null): EvolutionPoint =>
  ({ fecha, cumplimiento }) as EvolutionPoint

describe('diferencia semanal de la tarjeta de cumplimiento', () => {
  it('semana en curso frente a la anterior, en puntos', () => {
    // hoy domingo 13/12: la semana en curso es la del 07/12; la anterior cerró el 06/12 en 20 %
    expect(weekDeltaText([pt('2026-12-06', 0.2), pt('2026-12-13', 0.232)], '2026-12-13')).toBe(
      '+3,2 pts vs. semana anterior',
    )
    expect(weekDeltaText([pt('2026-12-06', 0.3), pt('2026-12-07', 0.3)], '2026-12-07')).toBe(
      'sin cambio vs. semana anterior',
    )
  })
  it('baja en puntos con signo menos', () => {
    expect(weekDeltaText([pt('2026-12-06', 0.3), pt('2026-12-13', 0.285)], '2026-12-13')).toBe(
      '−1,5 pts vs. semana anterior',
    )
  })
  it('sin la semana justo anterior (hueco) o sin datos de la semana de hoy, nada', () => {
    expect(weekDeltaText([pt('2026-11-29', 0.2), pt('2026-12-13', 0.3)], '2026-12-13')).toBeNull()
    expect(weekDeltaText([pt('2026-11-30', 0.2), pt('2026-12-06', 0.3)], '2026-12-13')).toBeNull()
  })
  it('sin semana anterior, o sin base, nada', () => {
    expect(weekDeltaText([pt('2026-12-13', 0.2)], '2026-12-13')).toBeNull()
    expect(weekDeltaText([pt('2026-12-06', null), pt('2026-12-13', 0.2)], '2026-12-13')).toBeNull()
    expect(weekDeltaText([], '2026-12-13')).toBeNull()
  })
})

describe('enlaces y referencias del inicio', () => {
  it('con un solo tablero, enlaza con su filtro; con los dos, sin enlace', () => {
    expect(heroLink(['areas'], { condicion: 'vencida' })).toBe('/indicadores/areas?condicion=vencida')
    expect(heroLink(['infraestructura'], {})).toBe('/indicadores/infraestructura')
    expect(heroLink(['areas', 'infraestructura'], { condicion: 'vencida' })).toBeUndefined()
    expect(heroLink([], {})).toBeUndefined()
  })
  it('«#N · Departamento»', () => {
    expect(actionRef({ seq: 7, departamento: { nombre: 'Recursos Humanos' } })).toBe('#7 · Recursos Humanos')
  })
})

describe('unidad de las tarjetas del encabezado', () => {
  it('singular solo con 1', () => {
    expect(heroUnit(1, 'acción', 'acciones')).toBe('acción')
    expect(heroUnit(1, 'documento', 'documentos')).toBe('documento')
    expect(heroUnit(0, 'acción', 'acciones')).toBe('acciones')
    expect(heroUnit(2, 'acción', 'acciones')).toBe('acciones')
    expect(heroUnit(12, 'documento', 'documentos')).toBe('documentos')
  })
  it('sin número (cargando), el plural', () => {
    expect(heroUnit(undefined, 'documento', 'documentos')).toBe('documentos')
    expect(heroUnit(null, 'documento', 'documentos')).toBe('documentos')
  })
})
