// Velocímetros de «Avance por departamento» (Indicadores – Áreas; fase 11, reglas-negocio §4.1). Geometría pura del
// SVG: bandas de color, ángulo de la aguja y arcos. Sin React: lo prueba gauge.test.ts.

/** Colores con significado del avance (explícitos, nunca la marca): tonos de la paleta de Mantine. */
export type GaugeColor = 'rojo' | 'amarillo' | 'verde'

export interface GaugeBand {
  /** Límite superior (exclusivo, 0..1) de la banda; la última llega a 1 (incluido). */
  hasta: number
  color: GaugeColor
}

/**
 * Cortes del cliente: rojo < 50 %, amarillo 50–79 %, verde ≥ 80 %. Constante única: si el cliente los cambia, se
 * cambian aquí (y en reglas-negocio §4.1).
 */
export const GAUGE_BANDS: readonly GaugeBand[] = [
  { hasta: 0.5, color: 'rojo' },
  { hasta: 0.8, color: 'amarillo' },
  { hasta: 1, color: 'verde' },
]

/** Color de Mantine de cada arco (el número va escrito en el recuadro azul de la marca). */
export const GAUGE_COLOR: Record<GaugeColor, string> = {
  rojo: 'var(--mantine-color-red-7)',
  amarillo: 'var(--mantine-color-yellow-6)',
  verde: 'var(--mantine-color-green-7)',
}

const clamp = (r: number) => Math.min(1, Math.max(0, r))

/** Banda del avance (`null` = sin acciones: sin banda). Se decide sobre el % entero que se muestra (`formatPct`
 * redondea): un «80 %» escrito siempre va en verde, aunque la razón sea 0,795. */
export function bandOf(ratio: number | null): GaugeColor | null {
  if (ratio === null || Number.isNaN(ratio)) return null
  const r = Math.round(clamp(ratio) * 100) / 100
  return (GAUGE_BANDS.find((b) => r < b.hasta) ?? GAUGE_BANDS[GAUGE_BANDS.length - 1]).color
}

/** Ángulo de la aguja en grados: −90 (0 %, a la izquierda) … 0 (50 %, arriba) … +90 (100 %, a la derecha). */
export function needleAngle(ratio: number): number {
  return clamp(ratio) * 180 - 90
}

/** Punto del semicírculo para una fracción 0..1 (0 = izquierda, 1 = derecha), con el centro abajo. */
export function pointAt(cx: number, cy: number, r: number, fraction: number): { x: number; y: number } {
  const a = Math.PI * (1 - clamp(fraction)) // π (izquierda) → 0 (derecha)
  return { x: round(cx + r * Math.cos(a)), y: round(cy - r * Math.sin(a)) }
}

const round = (n: number) => Math.round(n * 1000) / 1000

/** Trazo SVG del arco superior entre dos fracciones (en el sentido de las agujas del reloj, por arriba). */
export function arcPath(cx: number, cy: number, r: number, from: number, to: number): string {
  const a = pointAt(cx, cy, r, from)
  const b = pointAt(cx, cy, r, to)
  return `M ${a.x} ${a.y} A ${r} ${r} 0 0 1 ${b.x} ${b.y}`
}

/** Las bandas como arcos: [desde, hasta, color]. */
export function gaugeArcs(): { from: number; to: number; color: GaugeColor }[] {
  let from = 0
  return GAUGE_BANDS.map((b) => {
    const arc = { from, to: b.hasta, color: b.color }
    from = b.hasta
    return arc
  })
}
