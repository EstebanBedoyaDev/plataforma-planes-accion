// Aritmética del cronograma (Gantt) del plan. Puro y con precisión de día: barras, hitos, marcas y la línea "Hoy"
// se colocan en su día exacto; semanas y meses son solo la cabecera y la rejilla. Las posiciones van en días desde
// el inicio de la escala; el componente las multiplica por los píxeles por día.
import { mondayOf, nextMonthStart, partsOf, toDay } from './dates'
import { conditionText, formatDate, MONTHS } from './labels'

export interface GanttAction {
  seq: number
  accion: string
  responsable: { nombre: string } | null
  fecha_inicio: string | null
  fecha_limite: string
  fecha_limite_original: string
  fecha_cierre: string | null
  estado: string
  condicion: string
  dias_restantes: number | null
  avance: number | null
}

export interface GanttWeek {
  offset: number
  /** Día del mes del lunes ("5", "12"…). */
  label: string
}

export interface GanttMonth {
  offset: number
  length: number
  /** "octubre 2026" */
  label: string
  /** "oct 2026": pantallas estrechas */
  shortLabel: string
}

export interface GanttScale {
  /** Número de día (UTC) del primer lunes de la escala. */
  startDay: number
  /** Total de días (múltiplo de 7: semanas completas). */
  days: number
  weeks: GanttWeek[]
  months: GanttMonth[]
  /** Días desde el inicio hasta hoy en la planta; null si hoy cae fuera de la escala. */
  todayOffset: number | null
}

export const DEFAULT_MARGIN_DAYS = 7

/**
 * Escala desde la fecha más temprana (inicio, o fecha límite de los hitos) hasta la más tardía (fecha límite, límite
 * original o cierre), con `margin` días a cada lado, ampliada a semanas completas de lunes a domingo.
 * null si no hay acciones.
 */
export function buildScale(
  actions: GanttAction[],
  hoyPlanta: string,
  margin: number = DEFAULT_MARGIN_DAYS,
): GanttScale | null {
  const days = actions.flatMap((a) =>
    [a.fecha_inicio, a.fecha_limite, a.fecha_limite_original, a.fecha_cierre]
      .filter((x): x is string => !!x)
      .map(toDay),
  )
  if (days.length === 0) return null
  const startDay = mondayOf(Math.min(...days) - margin)
  const endExclusive = mondayOf(Math.max(...days) + margin) + 7
  const total = endExclusive - startDay

  const weeks: GanttWeek[] = []
  for (let offset = 0; offset < total; offset += 7) {
    weeks.push({ offset, label: String(partsOf(startDay + offset).date) })
  }

  const months: GanttMonth[] = []
  for (let day = startDay; day < endExclusive; ) {
    const next = Math.min(nextMonthStart(day), endExclusive)
    const { year, month } = partsOf(day)
    const name = MONTHS[month]
    months.push({
      offset: day - startDay,
      length: next - day,
      label: `${name} ${year}`,
      shortLabel: `${name.slice(0, 3)} ${year}`,
    })
    day = next
  }

  const today = toDay(hoyPlanta) - startDay
  return { startDay, days: total, weeks, months, todayOffset: today >= 0 && today < total ? today : null }
}

export interface GanttBar {
  /** Barra de inicio a fecha límite, o hito (rombo) en la fecha límite si no hay inicio. */
  kind: 'bar' | 'milestone'
  /** Día de inicio de la barra o del hito. */
  offset: number
  /** Días que ocupa, ambos extremos incluidos (1 para un hito). */
  length: number
  /** Días rellenos por el avance manual; null si no hay avance o es un hito. */
  progressLength: number | null
  /** Fecha límite original, solo si se reprogramó. */
  originalDueOffset: number | null
  /** Fecha de cierre (completada). */
  closeOffset: number | null
  cancelled: boolean
}

export function barOf(a: GanttAction, scale: GanttScale): GanttBar {
  const due = toDay(a.fecha_limite) - scale.startDay
  const start = a.fecha_inicio === null ? null : Math.min(toDay(a.fecha_inicio) - scale.startDay, due)
  const length = start === null ? 1 : due - start + 1
  return {
    kind: start === null ? 'milestone' : 'bar',
    offset: start ?? due,
    length,
    progressLength:
      start === null || a.avance === null ? null : (length * Math.min(Math.max(a.avance, 0), 100)) / 100,
    originalDueOffset:
      a.fecha_limite_original !== a.fecha_limite ? toDay(a.fecha_limite_original) - scale.startDay : null,
    closeOffset: a.fecha_cierre ? toDay(a.fecha_cierre) - scale.startDay : null,
    cancelled: a.estado === 'cancelada',
  }
}

/** Texto accesible de una fila: lo que la barra dice con colores y posiciones. */
export function rowLabel(a: GanttAction): string {
  const parts = [
    `Acción n.º ${a.seq}: ${a.accion}`,
    `Responsable: ${a.responsable?.nombre ?? 'sin asignar'}`,
    a.fecha_inicio ? `Inicio ${formatDate(a.fecha_inicio)}` : 'Sin fecha de inicio',
    `Fecha límite ${formatDate(a.fecha_limite)}` +
      (a.fecha_limite_original !== a.fecha_limite
        ? ` (reprogramada; la original era ${formatDate(a.fecha_limite_original)})`
        : ''),
  ]
  if (a.fecha_cierre) parts.push(`Completada el ${formatDate(a.fecha_cierre)}`)
  parts.push(`Condición: ${conditionText(a.condicion, a.dias_restantes)}`)
  if (a.avance !== null) parts.push(`Avance ${a.avance} %`)
  return parts.join('. ') + '.'
}
