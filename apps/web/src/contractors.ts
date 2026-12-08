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
}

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
  cuestionario: { codigo: string; version: string }
  editable: boolean
  contratos_visibles: boolean
  /** Puede subir un contrato ahora (lo calcula la API). */
  contrato_subible: boolean
  /** El primero es el vigente (inicio más reciente). */
  contratos: Contract[]
}

/** Campos editables de la ficha (lo que envía el formulario). */
export type ContractorInput = Partial<
  Omit<
    Contractor,
    'id' | 'activo' | 'cuestionario' | 'editable' | 'contratos_visibles' | 'contrato_subible' | 'contratos'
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

// ---------- revisores por tema ----------

export interface TopicReviewers {
  tema: ContractorTopic
  revisores: PersonRef[]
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
      return api<{ creados: number }>(`/api/v1/contratistas/importar/${loteId}/confirmar`, { method: 'POST', body })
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
