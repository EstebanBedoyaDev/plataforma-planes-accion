// Cliente HTTP mínimo. La sesión viaja en la cookie httpOnly; el navegador la envía sola (mismo origen).

// Error de validación de un campo (422 `{mensaje, errores}`); `campo` es la ruta en el cuerpo, p. ej. `departamentos.0.rol`.
export interface FieldError {
  campo: string | null
  detalle: string
}

export class ApiError extends Error {
  readonly status: number
  readonly errores: FieldError[]

  constructor(status: number, message: string, errores: FieldError[] = []) {
    super(message)
    this.status = status
    this.errores = errores
  }
}

const FALLBACK_ERROR = 'No se pudo conectar con el servidor. Intenta de nuevo.'

function isFieldError(e: unknown): e is FieldError {
  return (
    !!e &&
    typeof e === 'object' &&
    'detalle' in e &&
    typeof e.detalle === 'string' &&
    'campo' in e &&
    (e.campo === null || typeof e.campo === 'string')
  )
}

// Errores de servicio: `{detail}`. Validación (422): `{mensaje, errores: [{campo, detalle}]}`.
async function toApiError(res: Response): Promise<ApiError> {
  try {
    const body: unknown = await res.json()
    if (body && typeof body === 'object') {
      if ('detail' in body && typeof body.detail === 'string') return new ApiError(res.status, body.detail)
      if ('mensaje' in body && typeof body.mensaje === 'string') {
        const errores = 'errores' in body && Array.isArray(body.errores) ? body.errores.filter(isFieldError) : []
        const message = errores.length ? `${body.mensaje}: ${errores[0].detalle}` : body.mensaje
        return new ApiError(res.status, message, errores)
      }
    }
  } catch {
    // respuesta sin JSON
  }
  return new ApiError(res.status, FALLBACK_ERROR)
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  let res: Response
  try {
    res = await fetch(path, {
      ...init,
      credentials: 'same-origin',
      headers: { Accept: 'application/json', ...(init.body ? { 'Content-Type': 'application/json' } : {}), ...init.headers },
    })
  } catch {
    throw new ApiError(0, FALLBACK_ERROR)
  }
  if (!res.ok) throw await toApiError(res)
  return (res.status === 204 ? undefined : await res.json()) as T
}
