import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api } from './api'
import type { DepartmentRole, DeptRole, GlobalRole } from './auth'

export interface User {
  id: number
  nombre: string
  email: string | null
  rol_global: GlobalRole
  activo: boolean
  invitacion_pendiente: boolean
  departamentos: DepartmentRole[]
  /** La API dice si quien consulta puede editarlo, y si además puede desactivarlo (nunca a sí mismo). */
  gestionable: boolean
  desactivable: boolean
  /** Puede restablecerle la contraseña: gestionable, no es uno mismo, activo y con contraseña. */
  contrasena_restablecible: boolean
  /** Marcas del módulo de contratistas y si quien consulta puede cambiarlas (reglas-negocio §11). */
  gestor_contratistas: boolean
  revisor_contratistas: boolean
  permisos_contratistas_editables: boolean
}

export interface Membership {
  departamento_id: number
  rol: DeptRole
}

export interface Invitation {
  enlace_invitacion: string
  vence: string // ISO en UTC
}

export interface UserCreated extends Invitation {
  usuario: User
}

export interface UserInput {
  nombre: string
  email: string
  rol_global: GlobalRole
  departamentos: Membership[]
}

const KEY = ['users'] as const

export function useUsers(enabled = true) {
  return useQuery({ queryKey: KEY, queryFn: () => api<User[]>('/api/v1/users'), enabled })
}

function useUserMutation<V, R>(fn: (vars: V) => Promise<R>) {
  const qc = useQueryClient()
  return useMutation({ mutationFn: fn, onSuccess: () => qc.invalidateQueries({ queryKey: KEY }) })
}

export function useCreateUser() {
  return useUserMutation((body: UserInput) =>
    api<UserCreated>('/api/v1/users', { method: 'POST', body: JSON.stringify(body) }),
  )
}

export function useUpdateUser() {
  return useUserMutation(({ id, ...changes }: { id: number; nombre?: string; email?: string; rol_global?: GlobalRole }) =>
    api<User>(`/api/v1/users/${id}`, { method: 'PATCH', body: JSON.stringify(changes) }),
  )
}

export function useSetMemberships() {
  return useUserMutation(({ id, departamentos }: { id: number; departamentos: Membership[] }) =>
    api<User>(`/api/v1/users/${id}/departamentos`, { method: 'PUT', body: JSON.stringify({ departamentos }) }),
  )
}

/** Marcas «Gestor de contratistas» y «Revisor de contratistas»: cambiarlas cierra las sesiones de la persona. */
export function useSetContractorFlags() {
  return useUserMutation(
    ({ id, ...body }: { id: number; gestor_contratistas: boolean; revisor_contratistas: boolean }) =>
      api<User>(`/api/v1/users/${id}/permisos-contratistas`, { method: 'PUT', body: JSON.stringify(body) }),
  )
}

export function useSetActive() {
  return useUserMutation(({ id, activo }: { id: number; activo: boolean }) =>
    api<User>(`/api/v1/users/${id}/${activo ? 'reactivar' : 'desactivar'}`, { method: 'POST' }),
  )
}

/** Restablecer la contraseña de otra persona: cierra sus sesiones y devuelve un enlace de invitación nuevo. */
export function useResetPassword() {
  return useUserMutation(({ id, comentario }: { id: number; comentario: string }) =>
    api<Invitation>(`/api/v1/users/${id}/restablecer-contrasena`, {
      method: 'POST',
      body: JSON.stringify({ comentario }),
    }),
  )
}

export function useReissueInvitation() {
  return useUserMutation((id: number) => api<Invitation>(`/api/v1/users/${id}/invitacion`, { method: 'POST' }))
}
