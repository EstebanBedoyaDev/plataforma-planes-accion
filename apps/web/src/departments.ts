import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api } from './api'

export interface Department {
  id: number
  codigo: string
  nombre: string
  sede: string | null
  dias_aviso: number
  activo: boolean
}

export interface DepartmentInput {
  codigo: string
  nombre: string
  sede: string | null
  dias_aviso: number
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
    onSuccess: () => qc.invalidateQueries({ queryKey: KEY }),
  })
}
