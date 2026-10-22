import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, ApiError } from './api'

export interface DepartmentRole {
  id: number
  codigo: string
  nombre: string
  rol: 'jefe' | 'responsable' | 'consulta'
}

export interface Me {
  id: number
  nombre: string
  email: string | null
  rol_global: 'admin' | 'coordinador_planta' | 'gerencia' | 'usuario'
  departamentos: DepartmentRole[]
}

const ME_KEY = ['me'] as const

/** Usuario de la sesión actual; `null` si no hay sesión (401). */
export function useMe() {
  return useQuery({
    queryKey: ME_KEY,
    queryFn: async (): Promise<Me | null> => {
      try {
        return await api<Me>('/api/v1/auth/me')
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) return null
        throw e
      }
    },
    staleTime: 5 * 60 * 1000,
    retry: false,
  })
}

export function useLogin() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: { email: string; password: string }) =>
      api<Me>('/api/v1/auth/login', { method: 'POST', body: JSON.stringify(body) }),
    onSuccess: (me) => qc.setQueryData(ME_KEY, me),
  })
}

export function useLogout() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => api<void>('/api/v1/auth/logout', { method: 'POST' }),
    onSettled: () => {
      qc.clear()
      qc.setQueryData(ME_KEY, null)
    },
  })
}
