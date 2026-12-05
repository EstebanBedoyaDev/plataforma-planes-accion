import type { Action } from './plans'

/** Lo que reprogramar en bloque toca de las acciones que se ven (decisión del cliente, 2026-12-05). */
export interface RescheduleTargets {
  /** Las que el usuario puede editar: `editable` de la API, que ya excluye completadas, canceladas y propias. */
  targets: Action[]
  /** Las demás que se ven: completadas, canceladas o que el usuario no puede editar. */
  excluded: Action[]
}

export function rescheduleTargets(shown: readonly Action[]): RescheduleTargets {
  const targets: Action[] = []
  const excluded: Action[] = []
  for (const a of shown) (a.editable ? targets : excluded).push(a)
  return { targets, excluded }
}

/** Cuántas cambian de fecha: las que ya tienen la nueva no cuentan (la API las deja igual). */
export function changingCount(targets: readonly Action[], fecha: string): number {
  return fecha ? targets.filter((a) => a.fecha_limite !== fecha).length : targets.length
}

/** «1 acción» / «3 acciones». */
export function actionsText(n: number): string {
  return `${n} ${n === 1 ? 'acción' : 'acciones'}`
}
