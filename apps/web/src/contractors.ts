import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api } from './api'
import type { ContractorTopic } from './auth'
import { normalizeText } from './text'

/** Contratistas (reglas-negocio §11). Los permisos los decide la API (`editable`, `permisos.*`). */

export type ContractorCategory =
  'transporte_fruta' | 'transporte_aceite' | 'transporte_personal' | 'maquinaria' | 'comedores' | 'seguridad' | 'riego'

export const CATEGORIES: ContractorCategory[] = [
  'transporte_fruta',
  'transporte_aceite',
  'transporte_personal',
  'maquinaria',
  'comedores',
  'seguridad',
  'riego',
]

export const TOPICS: ContractorTopic[] = ['legal', 'laboral', 'sso', 'ambiental', 'trazabilidad']

export type ContractorScope = 'cultivo_extractora' | 'cadena_suministro' | 'servicio_general'
export type ContractorRisk = 'medio' | 'alto' | 'critico'

export interface ContractorListItem {
  id: number
  nombre: string
  categorias: ContractorCategory[]
  contacto: string | null
  telefono: string | null
  correo: string | null
  finca: string | null
  area_usuaria: string | null
  servicio: string | null
  activo: boolean
  /** Calculado por la API (§11.6): nunca se guarda. */
  estado: ContractorStatus
  /** Requisitos aplicables aceptados (sin los vencidos). */
  chequeados: number
  aplicables: number
  /** Aceptados con «Vence el» en 0–30 días y ya vencidos (etapa 2, 2026-12-08). */
  documentos_por_vencer: number
  documentos_vencidos: number
}

export type ContractorStatus = 'pendiente' | 'con_compromisos' | 'completo'

export interface PersonRef {
  id: number
  nombre: string
}

export interface Contract {
  id: number
  numero: string
  inicio: string
  fin: string
  vencido: boolean
  archivo: string
  tamano: number
  subido_por: PersonRef
  subido_en: string
}

export interface Contractor extends ContractorListItem {
  razon_social: string | null
  nit: string | null
  representante_legal: string | null
  trabajadores_asignados: number | null
  trabajadores_totales: number | null
  usa_subcontratistas: boolean | null
  subcontratistas: string | null
  alcance: ContractorScope | null
  riesgo: ContractorRisk | null
  cuestionario: Questionnaire
  /** Nombres cortos de lo que falta pedir al contratista (sin respuesta o rechazado). */
  faltantes: string[]
  /** Datos de la ficha que faltan para quedar «Completo». */
  faltantes_ficha: string[]
  /** Código de país para el enlace de WhatsApp. */
  codigo_pais: string
  editable: boolean
  contratos_visibles: boolean
  /** Puede subir un contrato ahora (lo calcula la API). */
  contrato_subible: boolean
  /** «Descargar expediente»: ve algún documento del contratista (lo calcula la API). */
  expediente_descargable: boolean
  /** El primero es el vigente (inicio más reciente). */
  contratos: Contract[]
}

/** Campos editables de la ficha (lo que envía el formulario). */
export type ContractorInput = Partial<
  Omit<
    Contractor,
    | 'id'
    | 'activo'
    | 'estado'
    | 'chequeados'
    | 'aplicables'
    | 'cuestionario'
    | 'faltantes'
    | 'faltantes_ficha'
    | 'codigo_pais'
    | 'editable'
    | 'contratos_visibles'
    | 'contrato_subible'
    | 'expediente_descargable'
    | 'contratos'
  >
>

const KEY = ['contractors'] as const

export function useContractors(includeInactive: boolean, enabled = true) {
  return useQuery({
    queryKey: [...KEY, 'list', includeInactive],
    queryFn: () => api<ContractorListItem[]>(`/api/v1/contratistas${includeInactive ? '?incluir_inactivos=true' : ''}`),
    enabled,
  })
}

export function useContractor(id: number) {
  return useQuery({
    queryKey: [...KEY, 'detail', id],
    queryFn: () => api<Contractor>(`/api/v1/contratistas/${id}`),
    enabled: Number.isInteger(id) && id > 0,
  })
}

function useContractorMutation<V, R>(fn: (vars: V) => Promise<R>) {
  const qc = useQueryClient()
  return useMutation({ mutationFn: fn, onSuccess: () => qc.invalidateQueries({ queryKey: KEY }) })
}

export function useCreateContractor() {
  return useContractorMutation((body: ContractorInput) =>
    api<Contractor>('/api/v1/contratistas', { method: 'POST', body: JSON.stringify(body) }),
  )
}

export function useUpdateContractor() {
  return useContractorMutation(({ id, changes }: { id: number; changes: ContractorInput }) =>
    api<Contractor>(`/api/v1/contratistas/${id}`, { method: 'PATCH', body: JSON.stringify(changes) }),
  )
}

export function useSetContractorActive() {
  return useContractorMutation(({ id, activo }: { id: number; activo: boolean }) =>
    api<Contractor>(`/api/v1/contratistas/${id}/${activo ? 'reactivar' : 'desactivar'}`, { method: 'POST' }),
  )
}

export function useUploadContract() {
  return useContractorMutation(
    ({ id, file, numero, inicio, fin }: { id: number; file: File; numero: string; inicio: string; fin: string }) => {
      const body = new FormData()
      body.append('archivo', file)
      body.append('numero', numero)
      body.append('inicio', inicio)
      body.append('fin', fin)
      return api<Contractor>(`/api/v1/contratistas/${id}/contratos`, { method: 'POST', body })
    },
  )
}

export const contractFilePath = (contractId: number) => `/api/v1/contratistas/contratos/${contractId}/archivo`

// ---------- cuestionario (§11.5–§11.8) ----------

export type Answer = 'si' | 'no' | 'na'
export type Review = 'por_revisar' | 'aceptado' | 'rechazado' | 'reemplazada' | 'reabierta' | 'retirada'
export type Expiry = 'vence_pronto' | 'vencido'
export type Applies = 'aplica' | 'no_aplica' | 'sin_determinar'

export interface RequirementFile {
  id: number
  nombre: string
  /** MIME detectado por contenido. */
  tipo: string
  tamano: number
  /** PDF o imagen: la bandeja lo muestra; Word y Excel se descargan. */
  previsualizable: boolean
  subido_por: PersonRef
  subido_en: string
  /** «Quitar» (subido por error, envío por revisar): quien lo subió o un Aprobador (lo decide la API). */
  retirable: boolean
}

export interface Submission {
  id: number
  respuesta: Answer
  compromiso: string | null
  /** Explicación del N/A u observación de un «Sí» sin archivo. */
  nota: string | null
  estado: Review
  enviado_por: PersonRef
  enviado_en: string
  revisado_por: PersonRef | null
  revisado_en: string | null
  motivo: string | null
  /** «Vence el» de un «Sí». */
  vence: string | null
  reabierto_por: PersonRef | null
  reabierto_en: string | null
  motivo_reapertura: string | null
  /** Vacía si quien consulta no puede ver los documentos del tema. */
  archivos: RequirementFile[]
}

export interface Requirement {
  clave: string
  nombre: string
  texto: string
  tema: ContractorTopic
  aplica: Applies
  respuestas_permitidas: Answer[]
  exige_archivo: boolean
  envio: Submission | null
  respondible: boolean
  revisable: boolean
  descargable: boolean
  /** El Aprobador puede reabrirlo (aceptado; nunca lo que envió o subió). */
  reabrible: boolean
  /** «Retirar respuesta» (por revisar y sin archivo): quien la envió o un Aprobador (lo decide la API). */
  retirable: boolean
  /** Aceptado con «Vence el»: vence en 0–30 días o ya vencido (cuenta como «falta»). */
  vencimiento: Expiry | null
}

export interface QuestionnaireSection {
  numero: number
  titulo: string
  requisitos: Requirement[]
}

export interface Questionnaire {
  codigo: string
  version: string
  tope_compromiso: string
  secciones: QuestionnaireSection[]
  /** Quien solo revisa ve y cuenta en «Por revisar» solo lo que puede revisar (como su bandeja). */
  por_revisar_propios: boolean
}

export const requirementFilePath = (fileId: number, preview = false) =>
  `/api/v1/contratistas/archivos/${fileId}${preview ? '?vista=true' : ''}`

export function useUploadRequirementFile() {
  return useContractorMutation(({ id, clave, file, vence }: { id: number; clave: string; file: File; vence?: string }) => {
    const body = new FormData()
    body.append('archivo', file)
    if (vence) body.append('vence', vence)
    return api<Contractor>(`/api/v1/contratistas/${id}/requisitos/${encodeURIComponent(clave)}/archivos`, {
      method: 'POST',
      body,
    })
  })
}

export function useAnswerRequirement() {
  return useContractorMutation(
    ({ id, clave, ...body }: { id: number; clave: string; respuesta: Answer; compromiso?: string; nota?: string }) =>
      api<Contractor>(`/api/v1/contratistas/${id}/requisitos/${encodeURIComponent(clave)}/respuesta`, {
        method: 'POST',
        body: JSON.stringify(body),
      }),
  )
}

export interface InboxItem {
  envio: Submission
  contratista: PersonRef
  requisito: { clave: string; nombre: string; texto: string; tema: ContractorTopic; seccion: number }
}

export function useReviewInbox(enabled = true) {
  return useQuery({
    queryKey: [...KEY, 'inbox'],
    queryFn: () => api<InboxItem[]>('/api/v1/contratistas/por-revisar'),
    enabled,
  })
}

/** «Por revisar» del inicio (fase 11): la regla del aviso diario, no la bandeja completa (un Aprobador no ve como
 * suyo lo de un tema que tiene revisor; nunca lo que la persona envió o subió). */
export interface MyPending {
  total: number
  /** Los primeros 5, lo más antiguo primero; sin archivos ni textos (el resto, en la bandeja). */
  items: { envio_id: number; contratista: PersonRef; requisito: { clave: string; nombre: string; tema: ContractorTopic } }[]
  /** Coordinador de planta: también lo que ningún revisor asignado puede revisar. */
  incluye_temas_sin_revisor: boolean
}

export function useMyContractorPending(enabled: boolean) {
  return useQuery({
    queryKey: [...KEY, 'inbox', 'mios'],
    queryFn: () => api<MyPending>('/api/v1/contratistas/por-revisar/mios'),
    enabled,
  })
}

export function useReviewSubmission() {
  return useContractorMutation(
    ({ id, accept, motivo, vence }: { id: number; accept: boolean; motivo?: string; vence?: string }) =>
      api<Submission>(`/api/v1/contratistas/envios/${id}/${accept ? 'aceptar' : 'rechazar'}`, {
        method: 'POST',
        body: JSON.stringify(accept ? (vence ? { vence } : {}) : { motivo }),
      }),
  )
}

/** Reabrir un requisito aceptado (Aprobador, con motivo): vuelve a «falta». */
export function useReopenSubmission() {
  return useContractorMutation(({ id, motivo }: { id: number; motivo: string }) =>
    api<Submission>(`/api/v1/contratistas/envios/${id}/reabrir`, { method: 'POST', body: JSON.stringify({ motivo }) }),
  )
}

/** Quitar un archivo subido por error (fase 11): devuelve la ficha. */
export function useWithdrawRequirementFile() {
  return useContractorMutation(({ fileId }: { fileId: number }) =>
    api<Contractor>(`/api/v1/contratistas/archivos/${fileId}`, { method: 'DELETE' }),
  )
}

/** Retirar una respuesta por revisar sin archivo (fase 11): devuelve la ficha. */
export function useWithdrawSubmission() {
  return useContractorMutation(({ id }: { id: number }) =>
    api<Contractor>(`/api/v1/contratistas/envios/${id}/retirar`, { method: 'POST' }),
  )
}

export interface ContractorSummary {
  categorias: { categoria: ContractorCategory; completos: number; con_compromisos: number; pendientes: number }[]
  temas: { tema: ContractorTopic; por_revisar: number }[]
  /** Compromisos como plan de acción (§11.10). `plan_id` solo si quien consulta puede ver el plan. */
  compromisos: { abiertos: number; por_vencer: number; vencidos: number; plan_id: number | null }
}

export function useContractorSummary(enabled = true) {
  return useQuery({
    queryKey: [...KEY, 'summary'],
    queryFn: () => api<ContractorSummary>('/api/v1/contratistas/resumen'),
    enabled,
  })
}

/** Estado del requisito para el chip: el del último envío, o si aplica. */
export type RequirementChip = 'sin_respuesta' | Review | 'no_aplica' | 'sin_determinar' | 'vencido'

export function requirementChip(r: Requirement): RequirementChip {
  if (r.aplica === 'no_aplica') return 'no_aplica'
  if (r.aplica === 'sin_determinar') return 'sin_determinar'
  if (r.vencimiento === 'vencido') return 'vencido'
  return r.envio?.estado ?? 'sin_respuesta'
}

/** Siguiente elemento de la bandeja tras decidir uno: el que ocupaba su lugar, o el anterior si era el último. */
export function nextInboxId(ids: number[], decided: number): number | null {
  const i = ids.indexOf(decided)
  const rest = ids.filter((x) => x !== decided)
  if (!rest.length) return null
  return rest[Math.min(Math.max(i, 0), rest.length - 1)]
}

// ---------- filtro del cuestionario (ficha) ----------

/** «Lo que falta» (sin respuesta o rechazado), «Por revisar» o «Todo». Solo cuentan los requisitos que aplican. */
export type QuestionnaireView = 'falta' | 'por_revisar' | 'todo'

export const QUESTIONNAIRE_VIEWS: QuestionnaireView[] = ['falta', 'por_revisar', 'todo']

/** `onlyOwn` (la API lo decide: `por_revisar_propios`): quien solo revisa ve en «Por revisar» solo lo que puede
 * revisar, como su bandeja. «Lo que falta» incluye lo reabierto y lo vencido. */
function inView(r: Requirement, view: QuestionnaireView, onlyOwn = false): boolean {
  if (view === 'todo') return true
  if (r.aplica !== 'aplica') return false
  const estado = r.envio?.estado
  if (view === 'falta') return !estado || estado === 'rechazado' || estado === 'reabierta' || r.vencimiento === 'vencido'
  return estado === 'por_revisar' && (!onlyOwn || r.revisable)
}

/** Las secciones con solo los requisitos de la vista; sin las que quedan vacías. `keep`: claves que siguen a la vista
 * aunque ya no entren (lo que se acaba de responder o subir no desaparece a mitad de la subida). */
export function filterQuestionnaire(
  sections: QuestionnaireSection[],
  view: QuestionnaireView,
  keep: ReadonlySet<string> = new Set(),
  onlyOwn = false,
): QuestionnaireSection[] {
  return sections
    .map((s) => ({ ...s, requisitos: s.requisitos.filter((r) => keep.has(r.clave) || inView(r, view, onlyOwn)) }))
    .filter((s) => s.requisitos.length > 0)
}

export function questionnaireViewCounts(
  sections: QuestionnaireSection[],
  onlyOwn = false,
): Record<QuestionnaireView, number> {
  const all = sections.flatMap((s) => s.requisitos)
  return {
    falta: all.filter((r) => inView(r, 'falta')).length,
    por_revisar: all.filter((r) => inView(r, 'por_revisar', onlyOwn)).length,
    todo: all.length,
  }
}

/** Vista inicial: quien gestiona (puede responder) ve lo que falta; quien solo revisa, lo por revisar. */
export function defaultQuestionnaireView({
  manages,
  reviews,
}: {
  manages: boolean
  reviews: boolean
}): QuestionnaireView {
  if (manages) return 'falta'
  return reviews ? 'por_revisar' : 'todo'
}

/** Resumen por categoría (tabla en escritorio, tarjetas en el celular): solo las categorías con contratistas. */
export function summaryCards(rows: ContractorSummary['categorias']) {
  return rows.map((r) => ({ ...r, total: r.completos + r.con_compromisos + r.pendientes })).filter((r) => r.total > 0)
}

/** Aviso de la lista tras importar (llega en el estado de la navegación): «N contratistas importados, M omitidos». */
export function importNotice(state: unknown): string | null {
  const r = (state as { importados?: { creados?: unknown; omitidas?: unknown } } | null)?.importados
  if (typeof r?.creados !== 'number' || typeof r.omitidas !== 'number') return null
  const n = r.creados
  const m = r.omitidas
  return `${n} contratista${n === 1 ? '' : 's'} importado${n === 1 ? '' : 's'}, ${m} omitido${m === 1 ? '' : 's'}`
}

// ---------- revisores por tema ----------

export interface TopicReviewers {
  tema: ContractorTopic
  revisores: PersonRef[]
  /** Nadie asignado puede revisarlo hoy: lo revisa el Aprobador (y avisa a los coordinadores). */
  sin_revisor: boolean
}

export interface ReviewersOverview {
  temas: TopicReviewers[]
  candidatos: PersonRef[]
}

export function useTopicReviewers(enabled = true) {
  return useQuery({
    queryKey: [...KEY, 'reviewers'],
    queryFn: () => api<ReviewersOverview>('/api/v1/contratistas/revisores'),
    enabled,
  })
}

export function useSetTopicReviewers() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ tema, usuarios }: { tema: ContractorTopic; usuarios: number[] }) =>
      api<ReviewersOverview>(`/api/v1/contratistas/revisores/${tema}`, {
        method: 'PUT',
        body: JSON.stringify({ usuarios }),
      }),
    onSuccess: (data) => {
      qc.setQueryData([...KEY, 'reviewers'], data)
      void qc.invalidateQueries({ queryKey: ['me'] }) // quien se asigna a sí mismo ve su tema al instante
    },
  })
}

// ---------- importador ----------

export interface ContractorImportRow {
  fila: number
  nombre: string
  categorias: ContractorCategory[]
  contacto: string | null
  telefono: string | null
  correo: string | null
  finca: string | null
  area_usuaria: string | null
  servicio: string | null
}

export interface ContractorImportPreview {
  lote_id: number
  archivo: string
  hoja: string
  contratistas: ContractorImportRow[]
  advertencias: string[]
  omitidas: { fila: number; motivo: string }[]
}

export const CONTRACTOR_TEMPLATE_URL = '/api/v1/contratistas/importar/plantilla'

export function usePreviewContractorImport() {
  return useMutation({
    mutationFn: (file: File) => {
      const body = new FormData()
      body.append('archivo', file)
      return api<ContractorImportPreview>('/api/v1/contratistas/importar/vista-previa', { method: 'POST', body })
    },
  })
}

export function useConfirmContractorImport() {
  return useContractorMutation(
    ({ loteId, file, aceptaOmitidas }: { loteId: number; file: File; aceptaOmitidas: boolean }) => {
      const body = new FormData()
      body.append('archivo', file)
      body.append('acepta_omitidas', String(aceptaOmitidas))
      return api<{ creados: number; omitidas: number }>(`/api/v1/contratistas/importar/${loteId}/confirmar`, {
        method: 'POST',
        body,
      })
    },
  )
}

export function useDiscardContractorImport() {
  return useMutation({
    mutationFn: (loteId: number) => api<void>(`/api/v1/contratistas/importar/${loteId}/descartar`, { method: 'POST' }),
  })
}

// ---------- lógica pura (lista) ----------

/** Pestaña de la lista: una categoría o todas. */
export type CategoryTab = ContractorCategory | 'todas'

/**
 * Contratistas de la pestaña que coinciden con la búsqueda: cada palabra debe aparecer (sin tildes ni mayúsculas)
 * en la empresa, el contacto, el servicio, la finca o el área usuaria. Orden por nombre.
 */
export function filterContractors<T extends ContractorListItem>(items: T[], tab: CategoryTab, query: string): T[] {
  const words = normalizeText(query).split(/\s+/).filter(Boolean)
  return items
    .filter((c) => tab === 'todas' || c.categorias.includes(tab))
    .filter((c) => {
      if (!words.length) return true
      const haystack = normalizeText(
        [c.nombre, c.contacto, c.servicio, c.finca, c.area_usuaria].filter(Boolean).join(' '),
      )
      return words.every((w) => haystack.includes(w))
    })
    .sort((a, b) => a.nombre.localeCompare(b.nombre, 'es'))
}

/** Cuántos contratistas hay en cada categoría (uno con dos categorías cuenta en las dos). */
export function countByCategory(items: ContractorListItem[]): Record<ContractorCategory, number> {
  const out = Object.fromEntries(CATEGORIES.map((c) => [c, 0])) as Record<ContractorCategory, number>
  for (const item of items) for (const c of item.categorias) out[c] += 1
  return out
}

/**
 * Cambios de la ficha respecto al contratista guardado: solo lo que cambió (texto vacío = sin dato, `null`).
 * Las categorías se comparan sin orden.
 */
export function contractorChanges(before: Contractor, after: ContractorInput): ContractorInput {
  const out: Record<string, unknown> = {}
  for (const [key, raw] of Object.entries(after)) {
    const value = typeof raw === 'string' ? raw.trim() || null : raw
    const prev = (before as unknown as Record<string, unknown>)[key]
    if (key === 'categorias') {
      const a = [...((prev as string[]) ?? [])].sort().join(',')
      const b = [...((value as string[]) ?? [])].sort().join(',')
      if (a !== b) out[key] = value
    } else if (value !== prev) {
      out[key] = value
    }
  }
  return out as ContractorInput
}

/** Responsable de los compromisos (§11.10): la gestora que recibe las acciones del plan «Compromisos de contratistas». */
export interface CommitmentsResponsible {
  responsable: PersonRef | null
  candidatos: PersonRef[]
  plan_id: number | null
}

export function useCommitmentsResponsible(enabled = true) {
  return useQuery({
    queryKey: [...KEY, 'commitments-responsible'],
    queryFn: () => api<CommitmentsResponsible>('/api/v1/contratistas/compromisos/responsable'),
    enabled,
  })
}

export function useSetCommitmentsResponsible() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (usuario_id: number | null) =>
      api<CommitmentsResponsible>('/api/v1/contratistas/compromisos/responsable', {
        method: 'PUT',
        body: JSON.stringify({ usuario_id }),
      }),
    onSuccess: (data) => {
      qc.setQueryData([...KEY, 'commitments-responsible'], data)
      void qc.invalidateQueries({ queryKey: KEY })
    },
  })
}

/** Una línea del resumen de compromisos (§11.10): «2 abiertos · 1 por vencer · 1 vencido». */
export function commitmentsText(c: ContractorSummary['compromisos']): string {
  if (c.abiertos === 0) return 'ninguno abierto'
  const parts = [`${c.abiertos} abierto${c.abiertos === 1 ? '' : 's'}`]
  if (c.por_vencer) parts.push(`${c.por_vencer} por vencer`)
  if (c.vencidos) parts.push(`${c.vencidos} vencido${c.vencidos === 1 ? '' : 's'}`)
  return parts.join(' · ')
}

/** Excel de todos los contratistas para auditoría (§11.11). */
export const EXPORT_PATH = '/api/v1/contratistas/exportar'

/** Expediente ZIP de un contratista: documentos aceptados que quien descarga ya puede ver, contrato y resumen. */
export function dossierPath(id: number): string {
  return `/api/v1/contratistas/${id}/expediente`
}
