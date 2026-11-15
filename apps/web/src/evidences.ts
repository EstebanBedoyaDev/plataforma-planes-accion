import { useMutation, useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { api, downloadFile, uploadWithProgress } from './api'
import { type Action, useInvalidate } from './plans'

/** Tipos y tamaño permitidos: los decide la API (el tipo real se valida por el contenido del archivo). */
export interface EvidenceLimits {
  tipos: { tipo: string; extensiones: string[]; mime: string }[]
  /** Valor para `<input type="file" accept>`. */
  accept: string
  max_mb: number
  max_pendientes: number
}

export function useEvidenceLimits(enabled: boolean) {
  return useQuery({
    queryKey: ['evidences', 'limites'],
    queryFn: () => api<EvidenceLimits>('/api/v1/evidences/limites'),
    enabled,
    staleTime: Infinity,
  })
}

/** Subida con progreso (0..1). Devuelve la acción actualizada. */
export function useUploadEvidence() {
  const invalidate = useInvalidate()
  const [progress, setProgress] = useState(0)
  const mutation = useMutation({
    mutationFn: ({ actionId, file }: { actionId: number; file: File }) => {
      setProgress(0)
      const body = new FormData()
      body.append('archivo', file)
      return uploadWithProgress<Action>(`/api/v1/actions/${actionId}/evidencias`, body, setProgress)
    },
    onSuccess: (a) => invalidate(a.plan_id),
  })
  return { ...mutation, progress }
}

export function useWithdrawEvidence() {
  const invalidate = useInvalidate()
  return useMutation({
    mutationFn: (evidenceId: number) => api<Action>(`/api/v1/evidences/${evidenceId}`, { method: 'DELETE' }),
    onSuccess: (a) => invalidate(a.plan_id),
  })
}

/** Descarga autorizada (queda en el registro de auditoría). */
export function useDownload() {
  return useMutation({
    mutationFn: ({ path, name }: { path: string; name?: string }) => downloadFile(path, name),
  })
}

export const evidenceDownloadPath = (id: number) => `/api/v1/evidences/${id}/descarga`
export const originalFilePath = (planId: number) => `/api/v1/plans/${planId}/archivo-original`
