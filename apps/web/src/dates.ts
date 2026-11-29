// Fechas de negocio (DATE sin hora, AAAA-MM-DD) como días enteros desde 1970-01-01 en UTC.
// Nunca se usa la zona del navegador: ni para "hoy" (viene de la API, `hoy_planta`) ni para colocar barras o
// entradas. Así nada se corre un día con el navegador en UTC-5 o UTC-6.

const MS_PER_DAY = 86_400_000

/** "2026-10-11" → número de día (UTC). */
export function toDay(iso: string): number {
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number)
  return Date.UTC(y, m - 1, d) / MS_PER_DAY
}

/** Número de día → "2026-10-11". */
export function toIso(day: number): string {
  return new Date(day * MS_PER_DAY).toISOString().slice(0, 10)
}

/** 0 = lunes … 6 = domingo (el 1970-01-01 fue jueves). */
export function weekday(day: number): number {
  return (((day + 3) % 7) + 7) % 7
}

/** Lunes de la semana del día. */
export function mondayOf(day: number): number {
  return day - weekday(day)
}

/** Día del mes (1..31) y mes (0..11) de un número de día. */
export function partsOf(day: number): { year: number; month: number; date: number } {
  const [y, m, d] = toIso(day).split('-').map(Number)
  return { year: y, month: m - 1, date: d }
}

/** Primer día del mes siguiente. */
export function nextMonthStart(day: number): number {
  const { year, month } = partsOf(day)
  return Date.UTC(year, month + 1, 1) / MS_PER_DAY
}

/** Días enteros de `desde` a `hasta` (negativo si `hasta` ya pasó): «Faltan N días» de las tarjetas de planes. */
export function daysBetween(desde: string, hasta: string): number {
  return toDay(hasta) - toDay(desde)
}
