// Fechas por prioridad del formato de Infraestructura (reglas-negocio §9, decisión del cliente 2026-11-25).
// Solo para MOSTRAR en la vista previa cuántas fechas se calculan y se ajustan: al confirmar, el servidor vuelve a
// calcularlas con la misma regla (`apply_priority_dates`) y es el que decide. Días enteros en UTC (dates.ts).
import { toDay, toIso } from './dates'

export type PriorityDays = { alta: number; media: number; baja: number }

export interface DatedRow {
  fila: number
  prioridad: string
  fecha_limite: string | null
  sin_fecha: boolean
}

export interface PriorityDatesPreview {
  /** Fecha calculada de cada fila sin fecha (AAAA-MM-DD), por número de fila del Excel. */
  fechas: Map<number, string>
  calculadas: number
  /** Calculadas que quedaron en la fecha de finalización (hoy + días pasaba de ella). */
  ajustadas: number
  /** Filas que ya traían fecha límite y pasan de la fecha de finalización. */
  propiasDespues: number
}

export const MAX_PRIORITY_DAYS = 365

export function validDays(d: PriorityDays): boolean {
  return Object.values(d).every((v) => Number.isInteger(v) && v >= 1 && v <= MAX_PRIORITY_DAYS)
}

export function previewPriorityDates(
  rows: DatedRow[],
  opts: { hoy: string; fin: string; dias: PriorityDays },
): PriorityDatesPreview {
  const hoy = toDay(opts.hoy)
  const fin = toDay(opts.fin)
  const fechas = new Map<number, string>()
  let ajustadas = 0
  let propiasDespues = 0
  for (const r of rows) {
    if (!r.sin_fecha) {
      if (r.fecha_limite && toDay(r.fecha_limite) > fin) propiasDespues++
      continue
    }
    const days = opts.dias[r.prioridad as keyof PriorityDays] ?? opts.dias.media
    const target = hoy + days
    if (target > fin) ajustadas++
    fechas.set(r.fila, toIso(Math.min(target, fin)))
  }
  return { fechas, calculadas: fechas.size, ajustadas, propiasDespues }
}
