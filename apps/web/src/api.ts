// Cliente HTTP mínimo. La sesión viaja en la cookie httpOnly; el navegador la envía sola (mismo origen).

// Error de validación de un campo (422 `{mensaje, errores}`); `campo` es la ruta en el cuerpo, p. ej. `departamentos.0.rol`.
export interface FieldError {
  campo: string | null
  detalle: string
}

// Lo que impide un cambio (409 `{detail, acciones?, planes?}`): p. ej. acciones abiertas o planes sin cerrar.
export interface ConflictAction {
  id: number
  plan_id: number
  plan: string
  seq: number
}

export interface ConflictPlan {
  id: number
  titulo: string
  estado: string
}

export class ApiError extends Error {
  readonly status: number
  readonly errores: FieldError[]
  readonly acciones: ConflictAction[]
  readonly planes: ConflictPlan[]

  constructor(
    status: number,
    message: string,
    errores: FieldError[] = [],
    conflict: { acciones?: ConflictAction[]; planes?: ConflictPlan[] } = {},
  ) {
    super(message)
    this.status = status
    this.errores = errores
    this.acciones = conflict.acciones ?? []
    this.planes = conflict.planes ?? []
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

function isConflictAction(e: unknown): e is ConflictAction {
  return (
    !!e &&
    typeof e === 'object' &&
    'id' in e &&
    typeof e.id === 'number' &&
    'plan_id' in e &&
    typeof e.plan_id === 'number' &&
    'plan' in e &&
    typeof e.plan === 'string' &&
    'seq' in e &&
    typeof e.seq === 'number'
  )
}

function isConflictPlan(e: unknown): e is ConflictPlan {
  return (
    !!e &&
    typeof e === 'object' &&
    'id' in e &&
    typeof e.id === 'number' &&
    'titulo' in e &&
    typeof e.titulo === 'string' &&
    'estado' in e &&
    typeof e.estado === 'string'
  )
}

// Errores de servicio: `{detail}` (los 409 pueden traer `acciones` y `planes`).
// Validación (422): `{mensaje, errores: [{campo, detalle}]}`.
async function toApiError(res: Response): Promise<ApiError> {
  try {
    const body: unknown = await res.json()
    if (body && typeof body === 'object') {
      if ('detail' in body && typeof body.detail === 'string') {
        const acciones = 'acciones' in body && Array.isArray(body.acciones) ? body.acciones.filter(isConflictAction) : []
        const planes = 'planes' in body && Array.isArray(body.planes) ? body.planes.filter(isConflictPlan) : []
        return new ApiError(res.status, body.detail, [], { acciones, planes })
      }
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
      // FormData (archivos): el navegador pone multipart con su boundary; no fijar Content-Type
      headers: {
        Accept: 'application/json',
        ...(typeof init.body === 'string' ? { 'Content-Type': 'application/json' } : {}),
        ...init.headers,
      },
    })
  } catch {
    throw new ApiError(0, FALLBACK_ERROR)
  }
  if (!res.ok) throw await toApiError(res)
  return (res.status === 204 ? undefined : await res.json()) as T
}
