// Importador de Excel (reglas-negocio §9). El backend decide todo: perfil, condición, alias, duplicados y permisos.
import { useMutation, useQueryClient } from '@tanstack/react-query'

import { api } from './api'
import type { DepartmentRef, Person } from './plans'

export interface PreviewRow {
  fila: number
  n: number | null
  hallazgo: string | null
  accion: string | null
  evidencia: string | null
  responsable: string | null
  responsable_id: number | null
  prioridad: string
  distrito: string | null
  finca: string | null
  categoria: string | null
  /** Infraestructura: el valor de su columna "Responsable" (áreas). */
  area: string | null
  fecha_inicio: string | null
  fecha_limite: string | null
  /** Infraestructura: sin fecha límite en el Excel; se fija al confirmar según la prioridad. */
  sin_fecha: boolean
  estado: string
  estado_excel: string | null
  condicion: string | null
  dias_restantes: number | null
}

export interface ImportPreview {
  lote_id: number
  archivo: string
  perfil: string
  plantilla: boolean
  departamento: DepartmentRef
  dias_aviso: number
  departamento_sugerido: string | null
  titulo_sugerido: string
  fecha_inicio: string | null
  /** Sugerencia para la fecha de finalización del plan. */
  fecha_limite_mas_lejana: string | null
  hoy_planta: string
  filas_sin_fecha: number
  por_prioridad_sin_fecha: Record<string, number>
  dias_prioridad_por_defecto: { alta: number; media: number; baja: number }
  resumen: {
    total: number
    vencidas: number
    por_vencer: number
    por_condicion: Record<string, number>
    cumplimiento_a_la_fecha: number | null
    avance_plan: number | null
  }
  filas: PreviewRow[]
  advertencias: string[]
  sin_resolver: string[]
  filas_omitidas: { fila: number; motivo: string }[]
  duplicado: { plan_id: number; titulo: string } | null
  candidatos: Person[]
}

export interface ImportDecisions {
  titulo: string
  /** Fecha de finalización del plan: obligatoria. */
  fecha_fin: string
  /** Obligatoria si hay filas sin fecha límite. */
  dias_prioridad: { alta: number; media: number; baja: number } | null
  estado: 'borrador' | 'activo'
  responsables: { nombre: string; usuario_id: number | null }[]
  acepta_duplicado: boolean
  acepta_omitidas: boolean
}

export const TEMPLATE_URL = '/api/v1/imports/plantilla'

export function usePreviewImport() {
  return useMutation({
    mutationFn: ({ file, departmentId }: { file: File; departmentId: number }) => {
      const body = new FormData()
      body.append('archivo', file)
      body.append('departamento_id', String(departmentId))
      return api<ImportPreview>('/api/v1/imports/preview', { method: 'POST', body })
    },
  })
}

/** El archivo se reenvía: el servidor lo vuelve a analizar y comprueba que es el mismo de la vista previa. */
export function useConfirmImport() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ loteId, file, decisions }: { loteId: number; file: File; decisions: ImportDecisions }) => {
      const body = new FormData()
      body.append('archivo', file)
      body.append('decisiones', JSON.stringify(decisions))
      return api<{ plan_id: number }>(`/api/v1/imports/${loteId}/confirm`, { method: 'POST', body })
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['plans'] })
      void qc.invalidateQueries({ queryKey: ['indicadores'] })
      void qc.invalidateQueries({ queryKey: ['actions'] }) // calendario: un plan importado puede nacer activo
    },
  })
}

export function useDiscardImport() {
  return useMutation({
    mutationFn: (loteId: number) => api<void>(`/api/v1/imports/${loteId}/discard`, { method: 'POST' }),
  })
}
