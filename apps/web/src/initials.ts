// Avatar del menú (fase 11): iniciales del nombre, sin fotos. Puro.

/** Palabras que no dan inicial («Jefatura de RH» → «JR»). */
const SKIP = new Set(['de', 'del', 'la', 'las', 'los', 'el', 'y', 'e'])

/** Hasta dos iniciales en mayúscula: de las dos primeras palabras con contenido, sin lo que va entre paréntesis
 * («Coordinación titular (prueba)» → «CT»). Una sola palabra, una inicial. Sin nombre, «?». */
export function initials(name: string): string {
  const words = name
    .replace(/\([^)]*\)/g, ' ')
    .split(/[\s·.,-]+/)
    .filter((w) => w && !SKIP.has(w.toLocaleLowerCase('es')))
  const letters = words.slice(0, 2).map((w) => Array.from(w)[0].toLocaleUpperCase('es'))
  return letters.join('') || '?'
}
