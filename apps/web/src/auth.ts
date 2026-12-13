import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, ApiError } from './api'

export type GlobalRole = 'admin' | 'coordinador_planta' | 'gerencia' | 'usuario'
export type DeptRole = 'jefe' | 'responsable' | 'consulta'
export type ContractorTopic = 'legal' | 'laboral' | 'sso' | 'ambiental' | 'trazabilidad'

export interface DepartmentRole {
  id: number
  codigo: string
  nombre: string
  rol: DeptRole
}

/** Calculados por la API con las reglas del dominio: la UI solo oculta lo que no aplica. */
export interface Permisos {
  ver_planes: boolean
  gestionar_planes: boolean
  gestionar_departamentos: boolean
  gestionar_usuarios: boolean
  roles_globales_asignables: GlobalRole[]
  roles_departamento_asignables: DeptRole[]
  /** Tableros que la API ofrece (ve algún departamento activo de ese tipo). */
  ver_tablero_areas: boolean
  ver_tablero_infraestructura: boolean
  /** Contratistas (reglas-negocio §11). */
  ver_contratistas: boolean
  gestionar_contratistas: boolean
  /** Temas que puede aceptar o rechazar (todos para un aprobador). */
  temas_revision: ContractorTopic[]
  ver_contratos: boolean
  gestionar_revisores: boolean
  /** Alerta «Los correos no están saliendo» (admin y Aprobadores, 2026-12-08). */
  ver_estado_correos: boolean
  /** Excel de contratistas para auditoría (Aprobador, gestores y revisores de Legal). */
  exportar_contratistas: boolean
  /** «Por revisar» de contratistas en el inicio: quien recibe el aviso diario (sus temas; el Aprobador, además los
   * temas sin revisor). */
  revisa_contratistas_inicio: boolean
}

/** Funciones encendidas en este despliegue: la UI solo oculta lo apagado. */
export interface Funciones {
  /** EVIDENCIAS_HABILITADAS (apagadas por defecto, decisión del cliente 2026-11-28). */
  evidencias: boolean
}

export interface Me {
  id: number
  nombre: string
  email: string | null
  rol_global: GlobalRole
  departamentos: DepartmentRole[]
  permisos: Permisos
  funciones: Funciones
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

/** Evidencias encendidas (de `/auth/me`, ya en caché dentro de la app). */
export function useEvidencesEnabled(): boolean {
  return useMe().data?.funciones.evidencias ?? false
}

export function useLogin() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: { email: string; password: string }) =>
      api<Me>('/api/v1/auth/login', { method: 'POST', body: JSON.stringify(body) }),
    onSuccess: (me) => qc.setQueryData(ME_KEY, me),
  })
}

/** «Cambiar mi contraseña»: la API conserva esta sesión y cierra las demás. */
export function useChangePassword() {
  return useMutation({
    mutationFn: (body: { actual: string; nueva: string }) =>
      api<void>('/api/v1/auth/contrasena', { method: 'POST', body: JSON.stringify(body) }),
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
