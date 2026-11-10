import { ApiError } from './api'

/**
 * Errores por campo de un 422 (`ApiError.errores`) indexados por `campo` (`nombre`, `departamentos.0.rol`…),
 * para el `error` de cada input.
 */
export function fieldErrors(error: unknown): Record<string, string> {
  const out: Record<string, string> = {}
  if (error instanceof ApiError) {
    for (const e of error.errores) {
      if (e.campo && !(e.campo in out)) out[e.campo] = e.detalle
    }
  }
  return out
}
