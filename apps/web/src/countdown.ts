// Cuenta regresiva de los tableros e inicio (rediseño, 2026-11-29; reglas-negocio §4.1). La API entrega `fin`: las
// 23:59:59 de la fecha de finalización en la zona de la planta, como instante UTC. Aquí solo se restan instantes:
// la zona del navegador nunca interviene.

export interface Remaining {
  dias: number
  horas: number
  minutos: number
  segundos: number
  /** Llegó al instante de fin: «Plan finalizado», sin números negativos. */
  terminado: boolean
}

export function splitRemaining(finIso: string, nowMs: number): Remaining {
  const ms = Date.parse(finIso) - nowMs
  if (!(ms > 0)) return { dias: 0, horas: 0, minutos: 0, segundos: 0, terminado: true }
  const total = Math.ceil(ms / 1000) // mientras quede una fracción, se ve 1 segundo
  return {
    dias: Math.floor(total / 86_400),
    horas: Math.floor((total % 86_400) / 3600),
    minutos: Math.floor((total % 3600) / 60),
    segundos: total % 60,
    terminado: false,
  }
}

export const pad2 = (n: number) => String(n).padStart(2, '0')
