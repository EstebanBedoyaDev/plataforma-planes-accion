// Cumplimiento marcado por el Aprobador (decisión del cliente, 2026-11-28; reglas-negocio §2.2). Quién puede marcar
// cumplida y desde qué estado lo decide la API (`transiciones_disponibles[].pide_cumplimiento`); aquí solo se da forma.

export const NOTE_MAX = 500
/** El avance manual llega a 99 %: el 100 % se registra al marcar la acción como cumplida. */
export const PROGRESS_OPEN_MAX = 99

interface Offers {
  transiciones_disponibles: { destino: string; pide_cumplimiento: boolean }[]
}

/** La API ofrece «Marcar cumplida» (con fecha de cumplimiento y nota) al usuario actual. */
export function offersMarkDone(a: Offers): boolean {
  return a.transiciones_disponibles.some((t) => t.destino === 'completada' && t.pide_cumplimiento)
}

/** Tope del campo de avance. Con las evidencias apagadas, 100 solo para quien puede marcarla cumplida (al llegar a
 * 100 se abre ese diálogo); con las evidencias encendidas, 100 como antes. */
export function progressMax(a: Offers, evidences = false): number {
  return evidences || offersMarkDone(a) ? 100 : PROGRESS_OPEN_MAX
}

export function wantsMarkDone(a: Offers, value: number): boolean {
  return value === 100 && offersMarkDone(a)
}

/** Cuerpo de «Marcar cumplida»: sin fecha, la API usa hoy en la planta; la nota vacía no se envía. */
export function completionBody(fecha: string, nota: string): { fecha_cumplimiento?: string; nota?: string } {
  const out: { fecha_cumplimiento?: string; nota?: string } = {}
  if (fecha) out.fecha_cumplimiento = fecha
  if (nota.trim()) out.nota = nota.trim()
  return out
}

/** «En revisión» (estado, condición, tarjetas, "Por revisar"): con las evidencias encendidas, o si aún queda alguna
 * de antes de apagarlas. */
export function showReview(evidences: boolean, ...counts: number[]): boolean {
  return evidences || counts.some((n) => n > 0)
}

export function withoutReview<T extends { value: string }>(options: T[], show: boolean): T[] {
  return show ? options : options.filter((o) => o.value !== 'en_revision')
}

/**
 * Botones de una fila de la lista (rediseño, 2026-11-29): solo la acción principal a la vista, «Marcar cumplida»
 * (o «Aprobar», con evidencias) o «Reabrir»; las demás transiciones van al menú «⋯» (y siguen en el detalle). Solo
 * reparte lo que la API ofrece (`transiciones_disponibles`): no decide permisos.
 */
export function splitTransitions<T extends { destino: string }>(estado: string, options: T[]): { primary: T | null; rest: T[] } {
  const isPrimary = (t: T) => t.destino === 'completada' || (estado === 'completada' && t.destino === 'en_progreso')
  const primary = options.find(isPrimary) ?? null
  return { primary, rest: options.filter((t) => t !== primary) }
}
