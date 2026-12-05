import { describe, expect, it } from 'vitest'

import type { Action, ActionStatus } from './plans'
import { actionsText, changingCount, rescheduleTargets } from './reschedule'

// `editable` lo calcula la API: false en completadas, canceladas y propias
const action = (id: number, estado: ActionStatus, editable = true, fecha_limite = '2026-12-15') =>
  ({ id, estado, editable, fecha_limite }) as Action

describe('reprogramar en bloque', () => {
  it('toma las que la API marca editables y deja fuera las demás', () => {
    const shown = [
      action(1, 'pendiente'),
      action(2, 'en_progreso'),
      action(3, 'en_revision'),
      action(4, 'completada', false),
      action(5, 'cancelada', false),
      action(6, 'pendiente', false), // p. ej. la propia del aprobador
    ]
    const { targets, excluded } = rescheduleTargets(shown)
    expect(targets.map((a) => a.id)).toEqual([1, 2, 3])
    expect(excluded.map((a) => a.id)).toEqual([4, 5, 6])
  })

  it('cuenta solo las que cambian de fecha', () => {
    const targets = [action(1, 'pendiente', true, '2027-01-22'), action(2, 'pendiente', true, '2026-12-15')]
    expect(changingCount(targets, '2027-01-22')).toBe(1)
    expect(changingCount(targets, '')).toBe(2)
  })

  it('singular y plural', () => {
    expect(actionsText(1)).toBe('1 acción')
    expect(actionsText(0)).toBe('0 acciones')
    expect(actionsText(12)).toBe('12 acciones')
  })
})
