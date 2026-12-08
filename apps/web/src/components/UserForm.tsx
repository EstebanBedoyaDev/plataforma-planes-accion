import { ActionIcon, Button, Checkbox, Group, Select, Stack, Text, TextInput } from '@mantine/core'
import { type FormEvent, useState } from 'react'

import type { DeptRole, GlobalRole, Permisos } from '../auth'
import { useDepartments } from '../departments'
import { fieldErrors } from '../fieldErrors'
import { DEPT_ROLE_LABEL, GLOBAL_ROLE_LABEL, labelOf } from '../labels'
import {
  type Invitation,
  type Membership,
  type User,
  useCreateUser,
  useSetContractorFlags,
  useSetMemberships,
  useUpdateUser,
} from '../users'
import { ErrorAlert } from './ConflictDetails'
import { InvitationLink } from './InvitationLink'

interface Row {
  departamento_id: number | null
  rol: DeptRole | null
}

function sameMemberships(a: Membership[], b: Membership[]): boolean {
  const key = (ms: Membership[]) =>
    ms
      .map((m) => `${m.departamento_id}:${m.rol}`)
      .sort()
      .join(',')
  return key(a) === key(b)
}

interface Props {
  user: User | null // null = alta
  permisos: Permisos
  onClose: () => void
}

/**
 * Alta y edición. Solo ofrece los roles que la API dice que quien edita puede asignar
 * (`permisos.roles_*_asignables`); el backend vuelve a validar todo.
 */
export function UserForm({ user, permisos, onClose }: Props) {
  const departments = useDepartments()
  const create = useCreateUser()
  const update = useUpdateUser()
  const setMemberships = useSetMemberships()
  const setFlags = useSetContractorFlags()
  const [created, setCreated] = useState<{ invitation: Invitation; nombre: string } | null>(null)

  const [nombre, setNombre] = useState(user?.nombre ?? '')
  const [email, setEmail] = useState(user?.email ?? '')
  const [rolGlobal, setRolGlobal] = useState<GlobalRole>(user?.rol_global ?? 'usuario')
  const [gestor, setGestor] = useState(user?.gestor_contratistas ?? false)
  const [revisor, setRevisor] = useState(user?.revisor_contratistas ?? false)
  const [rows, setRows] = useState<Row[]>(
    user ? user.departamentos.map((d) => ({ departamento_id: d.id, rol: d.rol })) : [],
  )

  if (created) {
    return (
      <Stack gap="md">
        <InvitationLink invitation={created.invitation} nombre={created.nombre} />
        <Group justify="flex-end">
          <Button onClick={onClose}>Listo</Button>
        </Group>
      </Stack>
    )
  }

  const errors = { ...fieldErrors(update.error), ...fieldErrors(setMemberships.error), ...fieldErrors(create.error) }
  const pending = create.isPending || update.isPending || setMemberships.isPending || setFlags.isPending
  const flagsChanged = !!user && (gestor !== user.gestor_contratistas || revisor !== user.revisor_contratistas)

  // Roles globales: solo si quien edita puede asignar alguno; el actual se conserva como opción.
  const globalOptions = Array.from(new Set<GlobalRole>([...permisos.roles_globales_asignables, rolGlobal])).map(
    (r) => ({ value: r, label: GLOBAL_ROLE_LABEL[r], disabled: !permisos.roles_globales_asignables.includes(r) }),
  )
  const currentDeptIds = new Set(user?.departamentos.map((d) => d.id) ?? [])
  const usedIds = new Set(rows.map((r) => r.departamento_id))
  const deptOptions = (rowValue: number | null) =>
    (departments.data ?? [])
      // Activos, o el que ya tenía (aunque esté inactivo) para no perderlo de vista
      .filter((d) => d.activo || currentDeptIds.has(d.id))
      .map((d) => ({
        value: String(d.id),
        label: d.activo ? `${d.codigo} · ${d.nombre}` : `${d.codigo} · ${d.nombre} (inactivo)`,
        disabled: (usedIds.has(d.id) && d.id !== rowValue) || !d.activo,
      }))
  const roleOptions = (current: DeptRole | null) =>
    Array.from(new Set<DeptRole>([...permisos.roles_departamento_asignables, ...(current ? [current] : [])])).map(
      (r) => ({
        value: r,
        label: labelOf(DEPT_ROLE_LABEL, r),
        disabled: !permisos.roles_departamento_asignables.includes(r),
      }),
    )

  const complete = rows.every((r) => r.departamento_id !== null && r.rol !== null)
  const memberships: Membership[] = rows
    .filter((r): r is { departamento_id: number; rol: DeptRole } => r.departamento_id !== null && r.rol !== null)
    .map((r) => ({ departamento_id: r.departamento_id, rol: r.rol }))

  function setRow(i: number, patch: Partial<Row>) {
    setRows(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)))
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    create.reset()
    update.reset()
    setMemberships.reset()
    setFlags.reset()
    if (!user) {
      create.mutate(
        { nombre, email, rol_global: rolGlobal, departamentos: memberships },
        {
          onSuccess: (res) =>
            setCreated({
              invitation: { enlace_invitacion: res.enlace_invitacion, vence: res.vence },
              nombre: res.usuario.nombre,
            }),
        },
      )
      return
    }
    try {
      const changes: { nombre?: string; email?: string; rol_global?: GlobalRole } = {}
      if (nombre !== user.nombre) changes.nombre = nombre
      if (email !== (user.email ?? '')) changes.email = email
      if (rolGlobal !== user.rol_global) changes.rol_global = rolGlobal
      if (Object.keys(changes).length) await update.mutateAsync({ id: user.id, ...changes })
      const before = user.departamentos.map((d) => ({ departamento_id: d.id, rol: d.rol }))
      if (!sameMemberships(before, memberships)) {
        await setMemberships.mutateAsync({ id: user.id, departamentos: memberships })
      }
      if (flagsChanged) {
        await setFlags.mutateAsync({ id: user.id, gestor_contratistas: gestor, revisor_contratistas: revisor })
      }
      onClose()
    } catch {
      // el error queda en la mutación correspondiente y se muestra abajo
    }
  }

  return (
    <form onSubmit={onSubmit} noValidate>
      <Stack gap="sm">
        <ErrorAlert error={create.error ?? update.error} />
        {update.isSuccess && setMemberships.isError && (
          <Text size="sm" c="dimmed">
            Los datos personales y el rol se guardaron; los departamentos no.
          </Text>
        )}
        <ErrorAlert error={setMemberships.error} title="No se pudieron guardar los departamentos" />
        <ErrorAlert error={setFlags.error} title="No se pudieron guardar los permisos de contratistas" />

        <TextInput
          label="Nombre completo"
          required
          maxLength={160}
          value={nombre}
          error={errors.nombre}
          onChange={(e) => setNombre(e.currentTarget.value)}
        />
        <TextInput
          label="Correo"
          type="email"
          inputMode="email"
          required
          maxLength={190}
          value={email}
          error={errors.email}
          onChange={(e) => setEmail(e.currentTarget.value)}
        />
        {permisos.roles_globales_asignables.length > 0 && (
          <Select
            label="Rol global"
            description="Alcance en toda la planta; «Usuario» si solo trabaja en sus departamentos"
            data={globalOptions}
            value={rolGlobal}
            allowDeselect={false}
            error={errors.rol_global}
            onChange={(v) => v && setRolGlobal(v as GlobalRole)}
          />
        )}

        <Stack gap={6}>
          <Text size="sm" fw={500}>
            Departamentos
          </Text>
          {departments.isError && <ErrorAlert error={departments.error} />}
          {rows.length === 0 && (
            <Text size="sm" c="dimmed">
              Sin departamentos.
            </Text>
          )}
          {rows.map((row, i) => (
            <Group key={i} gap="xs" align="flex-start" wrap="nowrap">
              <Select
                aria-label={`Departamento ${i + 1}`}
                placeholder="Departamento"
                data={deptOptions(row.departamento_id)}
                value={row.departamento_id === null ? null : String(row.departamento_id)}
                error={errors[`departamentos.${i}.departamento_id`]}
                onChange={(v) => setRow(i, { departamento_id: v === null ? null : Number(v) })}
                style={{ flex: 3, minWidth: 0 }}
              />
              <Select
                aria-label={`Rol en el departamento ${i + 1}`}
                placeholder="Rol"
                data={roleOptions(row.rol)}
                value={row.rol}
                error={errors[`departamentos.${i}.rol`]}
                onChange={(v) => setRow(i, { rol: v as DeptRole | null })}
                style={{ flex: 2, minWidth: 0 }}
              />
              <ActionIcon
                variant="subtle"
                color="red"
                size="lg"
                aria-label={`Quitar departamento ${i + 1}`}
                onClick={() => setRows(rows.filter((_, j) => j !== i))}
              >
                ×
              </ActionIcon>
            </Group>
          ))}
          {errors.departamentos && (
            <Text size="sm" c="red">
              {errors.departamentos}
            </Text>
          )}
          <Group>
            <Button
              variant="light"
              size="xs"
              disabled={permisos.roles_departamento_asignables.length === 0}
              onClick={() => setRows([...rows, { departamento_id: null, rol: null }])}
            >
              Añadir departamento
            </Button>
          </Group>
        </Stack>

        {user?.permisos_contratistas_editables && (
          <Stack gap={6}>
            <Text size="sm" fw={500}>
              Contratistas
            </Text>
            <Checkbox
              label="Gestor de contratistas"
              description="Ve los contratistas, edita fichas y sube contratos y documentos"
              checked={gestor}
              onChange={(e) => setGestor(e.currentTarget.checked)}
            />
            <Checkbox
              label="Revisor de contratistas"
              description="Revisa los temas que se le asignen en «Revisores por tema»; quitarlo lo saca de sus temas"
              checked={revisor}
              onChange={(e) => setRevisor(e.currentTarget.checked)}
            />
            {flagsChanged && (
              <Text size="xs" c="dimmed">
                Al guardar se cerrarán las sesiones abiertas de esta persona.
              </Text>
            )}
          </Stack>
        )}

        <Group justify="flex-end" mt="xs">
          <Button variant="default" onClick={onClose}>
            Cancelar
          </Button>
          <Button type="submit" loading={pending} disabled={!nombre.trim() || !email.trim() || !complete}>
            {user ? 'Guardar cambios' : 'Crear e invitar'}
          </Button>
        </Group>
      </Stack>
    </form>
  )
}
