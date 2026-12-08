import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api } from './api'

export interface Department {
  id: number
  codigo: string
  nombre: string
  sede: string | null
  dias_aviso: number
  activo: boolean
  /** En qué tablero salen sus planes: «Indicadores – Áreas» o «– Infraestructura» (reglas-negocio §4.1). */
  tipo: DepartmentKind
}

/** `contratistas`: compromisos de contratistas (§11.10); lo pone el sistema, el admin no lo elige. */
export type DepartmentKind = 'areas' | 'infraestructura' | 'contratistas'

export interface DepartmentInput {
  codigo: string
  nombre: string
  sede: string | null
  /** Si falta al crear, la API aplica el valor por defecto de la planta. */
  dias_aviso?: number
  tipo?: DepartmentKind
}

const KEY = ['departments'] as const

/** Admin: catálogo completo (también inactivos). Coordinador y demás: activos que puede ver. */
export function useDepartments(enabled = true) {
  return useQuery({ queryKey: KEY, queryFn: () => api<Department[]>('/api/v1/departments'), enabled })
}

export function useCreateDepartment() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: DepartmentInput) =>
      api<Department>('/api/v1/departments', { method: 'POST', body: JSON.stringify(body) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: KEY }),
  })
}

export function useUpdateDepartment() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, ...changes }: Partial<DepartmentInput> & { activo?: boolean; id: number }) =>
      api<Department>(`/api/v1/departments/${id}`, { method: 'PATCH', body: JSON.stringify(changes) }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: KEY })
      // Los días de aviso cambian la condición "por vencer" de las acciones y los indicadores
      for (const key of ['plans', 'plan', 'actions', 'indicadores']) void qc.invalidateQueries({ queryKey: [key] })
    },
  })
}
