import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api } from './api'

export type PlanStatus = 'borrador' | 'activo' | 'cerrado'
export type ActionStatus = 'pendiente' | 'en_progreso' | 'en_revision' | 'completada' | 'cancelada'
export type FindingType = 'nc_mayor' | 'nc_menor' | 'observacion' | 'nc_interna' | 'mejora'
export type Priority = 'alta' | 'media' | 'baja'
export type Condition = 'al_dia' | 'por_vencer' | 'vencida' | 'en_revision' | 'cumplida' | 'cumplida_tarde' | 'cancelada'

/** Indicadores calculados por la API (sin canceladas). Razones 0..1, o null si no hay base para calcularlas. */
export interface Indicators {
  total: number
  completadas: number
  completadas_a_tiempo: number
  vencidas: number
  por_vencer: number
  en_revision: number
  /** KPI principal: completadas / total sin canceladas (decisión del cliente, 2026-11-29). */
  cumplimiento_a_la_fecha: number | null
  oportunidad: number | null
}

export interface DepartmentRef {
  id: number
  codigo: string
  nombre: string
  /** Tablero donde salen sus planes: «Indicadores – Áreas» o «– Infraestructura» (lo fija el admin). */
  tipo: 'areas' | 'infraestructura' | 'contratistas'
}

export interface Person {
  id: number
  nombre: string
}

/** Lo que el usuario actual puede hacer lo calcula la API: la UI solo oculta lo que no aplica. */
export interface Plan {
  id: number
  departamento_id: number
  departamento: DepartmentRef
  titulo: string
  fecha_inicio: string
  /** Fecha de finalización (meta del conteo regresivo). Null solo en planes anteriores a la fase 8. */
  fecha_fin: string | null
  auditoria_id: number | null
  estado: PlanStatus
  transiciones_disponibles: { destino: PlanStatus; motivo_obligatorio: boolean }[]
  editable: boolean
  acciones_creables: boolean
  /** Al crear una acción: el responsable es obligatorio (quien crea no podrá asignarlo después). */
  responsable_obligatorio: boolean
  /** «Reprogramar» en bloque; qué acciones entran lo dice el `editable` de cada una. */
  reprogramable: boolean
  indicadores: Indicators
  /** Fecha de corte de los indicadores (hoy en la planta). */
  hoy_planta: string
}

export type ReviewStatus = 'pendiente' | 'aprobada' | 'rechazada'

/**
 * Evidencia de una acción. Estado y fecha los ve todo el que ve la acción; nombre, tipo, tamaño, quién la subió,
 * quién la revisó y el comentario solo llegan (no null) a quien puede descargarla (`descargable`).
 */
export interface Evidence {
  id: number
  estado_revision: ReviewStatus
  subida_el: string
  /** Fecha en la zona de la planta (AAAA-MM-DD). */
  fecha_subida: string
  descargable: boolean
  retirable: boolean
  nombre_archivo: string | null
  tipo: string | null
  tamano: number | null
  subida_por: Person | null
  revisada_por: Person | null
  revisada_el: string | null
  fecha_revision: string | null
  comentario_revision: string | null
}

export interface Action {
  id: number
  plan_id: number
  seq: number
  hallazgo: string | null
  accion: string
  evidencia_esperada: string | null
  tipo_hallazgo: FindingType | null
  prioridad: Priority
  distrito: string | null
  finca: string | null
  categoria: string | null
  area: string | null
  responsable: Person | null
  fecha_inicio: string | null
  fecha_limite: string
  fecha_limite_original: string
  /** La fecha límite pasa de la fecha de finalización del plan (se guarda igual; la UI lo advierte). */
  pasa_fin_plan: boolean
  estado: ActionStatus
  avance: number | null
  fecha_envio: string | null
  /** Fecha de cumplimiento: la que cuenta para "a tiempo / tarde". */
  fecha_cierre: string | null
  /** «Cómo se verificó»; null si no hay o si el usuario no la puede ver (como las evidencias). */
  nota_cumplimiento: string | null
  /** `pide_cumplimiento`: «Marcar cumplida» (fecha de cumplimiento y nota). */
  transiciones_disponibles: { destino: ActionStatus; comentario_obligatorio: boolean; pide_cumplimiento: boolean }[]
  editable: boolean
  avance_editable: boolean
  responsable_editable: boolean
  /** Solo el responsable, con el plan activo y la acción pendiente o en progreso. */
  evidencia_subible: boolean
  evidencias: Evidence[]
  /** Calculados por la API en cada respuesta (nunca guardados). */
  condicion: Condition
  /** Negativo = días de atraso; null si está cerrada. */
  dias_restantes: number | null
  /** 0..1, avance esperado por el tiempo transcurrido (columna K del Excel); null si está cerrada. */
  avance_esperado: number | null
}

export interface PlanDetail extends Plan {
  acciones: Action[]
  /** Plan importado con su archivo guardado y el usuario es aprobador. */
  archivo_original_descargable: boolean
}

export interface ActionWithPlan extends Action {
  plan: { id: number; titulo: string; estado: PlanStatus; departamento: DepartmentRef }
}

export interface DepartmentIndicators {
  departamento: DepartmentRef
  dias_aviso: number
  planes_activos: number
  indicadores: Indicators
}

export interface PlantIndicators {
  hoy_planta: string
  departamentos: DepartmentIndicators[]
  /** Solo para quien ve todos los departamentos. */
  planta: Indicators | null
}

export interface PlanInput {
  departamento_id: number
  titulo: string
  fecha_inicio: string
  fecha_fin: string
  estado: 'borrador' | 'activo'
}

export interface ActionInput {
  hallazgo: string | null
  accion: string
  evidencia_esperada: string | null
  tipo_hallazgo: FindingType | null
  prioridad: Priority
  distrito: string | null
  finca: string | null
  categoria: string | null
  area: string | null
  fecha_inicio: string | null
  responsable_id: number | null
  fecha_limite: string
}

const PLANS = ['plans'] as const
const planKey = (id: number) => ['plan', id] as const
const MY_ACTIONS = ['actions', 'mias'] as const
const TO_REVIEW = ['actions', 'por-revisar'] as const

export function usePlans(filters: { departamento_id?: number; estado?: PlanStatus }) {
  const qs = new URLSearchParams()
  if (filters.departamento_id) qs.set('departamento_id', String(filters.departamento_id))
  if (filters.estado) qs.set('estado', filters.estado)
  const query = qs.toString()
  return useQuery({
    queryKey: [...PLANS, filters],
    queryFn: () => api<Plan[]>(`/api/v1/plans${query ? `?${query}` : ''}`),
  })
}

export function usePlan(id: number) {
  return useQuery({ queryKey: planKey(id), queryFn: () => api<PlanDetail>(`/api/v1/plans/${id}`) })
}

export function useMyActions() {
  return useQuery({ queryKey: MY_ACTIONS, queryFn: () => api<ActionWithPlan[]>('/api/v1/actions/mias') })
}

export function useActionsToReview(enabled: boolean) {
  return useQuery({
    queryKey: TO_REVIEW,
    queryFn: () => api<ActionWithPlan[]>('/api/v1/actions/por-revisar'),
    enabled,
  })
}

export function useIndicators(enabled = true) {
  return useQuery({
    queryKey: ['indicadores'],
    queryFn: () => api<PlantIndicators>('/api/v1/indicadores'),
    enabled,
  })
}

export function usePossibleResponsibles(planId: number, enabled: boolean) {
  return useQuery({
    queryKey: ['plan', planId, 'responsables-posibles'],
    queryFn: () => api<Person[]>(`/api/v1/plans/${planId}/responsables-posibles`),
    enabled,
  })
}

export interface Suggestions {
  distritos: string[]
  fincas: string[]
  categorias: string[]
  areas: string[]
}

/** Valores ya usados en el departamento del plan (sugerencias del formulario de acciones). */
export function useSuggestions(planId: number, enabled: boolean) {
  return useQuery({
    queryKey: ['plan', planId, 'sugerencias'],
    queryFn: () => api<Suggestions>(`/api/v1/plans/${planId}/sugerencias`),
    enabled,
  })
}

/** Atajo +1/+2/+3 meses: lo calcula la API (desde la fecha de inicio o desde hoy en la planta). */
export function suggestDueDate(months: 1 | 2 | 3, start: string | null) {
  const qs = new URLSearchParams({ meses: String(months) })
  if (start) qs.set('inicio', start)
  return api<{ fecha_limite: string; hoy_planta: string }>(`/api/v1/actions/plazo-sugerido?${qs}`)
}

/** Tras cualquier cambio: listas de planes, el detalle y las listas de inicio. */
export function useInvalidate() {
  const qc = useQueryClient()
  return (planId?: number) => {
    void qc.invalidateQueries({ queryKey: PLANS })
    void qc.invalidateQueries({ queryKey: ['actions'] })
    void qc.invalidateQueries({ queryKey: ['indicadores'] })
    if (planId !== undefined) void qc.invalidateQueries({ queryKey: planKey(planId) })
  }
}

export function useCreatePlan() {
  const invalidate = useInvalidate()
  return useMutation({
    mutationFn: (body: PlanInput) => api<Plan>('/api/v1/plans', { method: 'POST', body: JSON.stringify(body) }),
    onSuccess: () => invalidate(),
  })
}

export function useUpdatePlan() {
  const invalidate = useInvalidate()
  return useMutation({
    mutationFn: ({
      id,
      ...changes
    }: {
      id: number
      titulo?: string
      fecha_inicio?: string
      fecha_fin?: string
      estado?: PlanStatus
      motivo?: string
    }) =>
      api<Plan>(`/api/v1/plans/${id}`, { method: 'PATCH', body: JSON.stringify(changes) }),
    onSuccess: (plan) => invalidate(plan.id),
  })
}

export function useCreateAction() {
  const invalidate = useInvalidate()
  return useMutation({
    mutationFn: ({ planId, ...body }: ActionInput & { planId: number }) =>
      api<Action>(`/api/v1/plans/${planId}/actions`, { method: 'POST', body: JSON.stringify(body) }),
    onSuccess: (a) => invalidate(a.plan_id),
  })
}

/** Reprogramar en bloque (2026-12-05): todo o nada, con motivo; la API avisa una vez a cada responsable. */
export function useRescheduleActions(planId: number) {
  const invalidate = useInvalidate()
  return useMutation({
    mutationFn: (body: { acciones: number[]; fecha_limite: string; motivo: string }) =>
      api<{ reprogramadas: number; sin_cambio: number }>(`/api/v1/plans/${planId}/reprogramar`, {
        method: 'POST',
        body: JSON.stringify(body),
      }),
    onSuccess: () => invalidate(planId),
  })
}

export function useUpdateAction() {
  const invalidate = useInvalidate()
  return useMutation({
    mutationFn: ({ id, ...changes }: Partial<ActionInput> & { id: number; motivo?: string }) =>
      api<Action>(`/api/v1/actions/${id}`, { method: 'PATCH', body: JSON.stringify(changes) }),
    onSuccess: (a) => invalidate(a.plan_id),
  })
}

export function useUpdateProgress() {
  const invalidate = useInvalidate()
  return useMutation({
    mutationFn: ({ id, avance }: { id: number; avance: number }) =>
      api<Action>(`/api/v1/actions/${id}/avance`, { method: 'PATCH', body: JSON.stringify({ avance }) }),
    onSuccess: (a) => invalidate(a.plan_id),
  })
}

export function useTransition() {
  const invalidate = useInvalidate()
  return useMutation({
    mutationFn: ({
      id,
      destino,
      comentario,
      cumplimiento,
    }: {
      id: number
      destino: ActionStatus
      comentario?: string
      /** Solo al marcar cumplida (`completionBody`). */
      cumplimiento?: { fecha_cumplimiento?: string; nota?: string }
    }) =>
      api<Action>(`/api/v1/actions/${id}/transicion`, {
        method: 'POST',
        body: JSON.stringify({ destino, ...(comentario ? { comentario } : {}), ...cumplimiento }),
      }),
    onSuccess: (a) => invalidate(a.plan_id),
  })
}
