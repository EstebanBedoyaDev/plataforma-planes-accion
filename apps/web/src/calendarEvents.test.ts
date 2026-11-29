import { afterEach, describe, expect, it } from 'vitest'

import { apiRange, type CalendarEntry, entryLabel, filterEntries, toEvents } from './calendarEvents'

const ZONES = ['UTC', 'America/Bogota', 'America/Mexico_City']
const original = process.env.TZ
afterEach(() => {
  process.env.TZ = original
})

function entry(over: Partial<CalendarEntry> = {}): CalendarEntry {
  return {
    accion_id: 1,
    plan_id: 2,
    plan_titulo: 'Plan SSO',
    departamento: { id: 3, codigo: 'SSO', nombre: 'Seguridad', tipo: 'areas' },
    seq: 4,
    accion: 'Reponer botiquines',
    fecha_limite: '2026-10-31',
    estado: 'pendiente',
    condicion: 'vencida',
    dias_restantes: -2,
    responsable: null,
    ...over,
  }
}

describe('filtros', () => {
  const open = entry({ accion_id: 1 })
  const done = entry({ accion_id: 2, estado: 'completada', condicion: 'cumplida' })
  const cancelled = entry({ accion_id: 3, estado: 'cancelada', condicion: 'cancelada' })
  const ids = (xs: CalendarEntry[]) => xs.map((x) => x.accion_id)

  it('canceladas ocultas por defecto', () => {
    expect(ids(filterEntries([open, done, cancelled], { hideClosed: false, showCancelled: false }))).toEqual([1, 2])
  })
  it('ocultar cerradas quita las completadas', () => {
    expect(ids(filterEntries([open, done, cancelled], { hideClosed: true, showCancelled: false }))).toEqual([1])
  })
  it('mostrar canceladas', () => {
    expect(ids(filterEntries([open, done, cancelled], { hideClosed: true, showCancelled: true }))).toEqual([1, 3])
  })
})

describe.each(ZONES)('eventos y rango (TZ=%s)', (zone) => {
  it('evento de día completo en la fecha límite, con texto de condición', () => {
    process.env.TZ = zone
    const [e] = toEvents([entry()])
    expect(e.start).toBe('2026-10-31')
    expect(e.allDay).toBe(true)
    expect(e.title).toBe('SSO n.º 4 · Reponer botiquines')
    expect(e.extendedProps.conditionText).toBe('Vencida hace 2 días')
    expect(e.borderColor).toBe('var(--mantine-color-red-6)')
    expect(e.url).toBe('/planes/2?accion=1')
  })

  it('texto accesible con condición y fecha', () => {
    process.env.TZ = zone
    expect(entryLabel(entry())).toBe(
      'Vencida hace 2 días. SSO · Plan SSO · acción n.º 4: Reponer botiquines. Fecha límite 31/10/2026. ' +
        'Responsable: sin asignar',
    )
  })

  it('rango visible (fin exclusivo en UTC) → desde/hasta inclusivos', () => {
    process.env.TZ = zone
    const start = new Date(Date.UTC(2026, 8, 28))
    const end = new Date(Date.UTC(2026, 10, 9))
    expect(apiRange(start, end)).toEqual({ desde: '2026-09-28', hasta: '2026-11-08' })
  })
})
