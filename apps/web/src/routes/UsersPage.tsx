import {
  Badge,
  Button,
  Card,
  Group,
  Loader,
  Modal,
  Select,
  SimpleGrid,
  Stack,
  Table,
  Text,
  Textarea,
  TextInput,
  Title,
} from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { useMemo, useState } from 'react'
import { useOutletContext } from 'react-router'

import type { GlobalRole, Me } from '../auth'
import { ErrorAlert } from '../components/ConflictDetails'
import { InvitationLink } from '../components/InvitationLink'
import { NoAccess } from '../components/NoAccess'
import { UserForm } from '../components/UserForm'
import { useDepartments } from '../departments'
import { fieldErrors } from '../fieldErrors'
import { DEPT_ROLE_LABEL, GLOBAL_ROLE_LABEL, labelOf, userStatus } from '../labels'
import {
  type Invitation,
  type User,
  useReissueInvitation,
  useResetPassword,
  useSetActive,
  useUsers,
} from '../users'

type StatusFilter = 'activos' | 'activo' | 'inactivo' | 'pendiente'

const STATUS_OPTIONS: { value: StatusFilter; label: string }[] = [
  { value: 'activos', label: 'Activos (con invitación pendiente)' },
  { value: 'activo', label: 'Activo' },
  { value: 'pendiente', label: 'Invitación pendiente' },
  { value: 'inactivo', label: 'Inactivo' },
]

function matchesStatus(u: User, s: StatusFilter): boolean {
  if (s === 'activos') return u.activo
  if (s === 'inactivo') return !u.activo
  if (s === 'pendiente') return u.activo && u.invitacion_pendiente
  return u.activo && !u.invitacion_pendiente
}

function normalize(text: string): string {
  return text.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLowerCase()
}

function StatusBadge({ user }: { user: User }) {
  const s = userStatus(user)
  return (
    <Badge color={s.color} variant="light">
      {s.label}
    </Badge>
  )
}

function Memberships({ user }: { user: User }) {
  if (!user.departamentos.length) return <Text size="sm" c="dimmed">—</Text>
  return (
    <Stack gap={0}>
      {user.departamentos.map((d) => (
        <Text key={d.id} size="sm">
          {d.codigo} · {labelOf(DEPT_ROLE_LABEL, d.rol)}
        </Text>
      ))}
    </Stack>
  )
}

export function UsersPage() {
  const me = useOutletContext<Me>()
  const allowed = me.permisos.gestionar_usuarios
  const users = useUsers(allowed)
  const departments = useDepartments(allowed)
  const setActive = useSetActive()
  const reissue = useReissueInvitation()
  const resetPassword = useResetPassword()
  const fullScreen = useMediaQuery('(max-width: 36em)')

  const [search, setSearch] = useState('')
  const [roleFilter, setRoleFilter] = useState<string | null>(null)
  const [deptFilter, setDeptFilter] = useState<string | null>(null)
  // Por defecto solo los activos (decisión del cliente, 2026-11-29); «Inactivo» o vaciar el filtro los muestra
  const [statusFilter, setStatusFilter] = useState<string | null>('activos')
  const [editing, setEditing] = useState<User | 'new' | null>(null)
  const [confirming, setConfirming] = useState<User | null>(null)
  // invitation null = emitiéndose (o falló: el error está en `reissue`)
  const [reissued, setReissued] = useState<{ invitation: Invitation | null; nombre: string } | null>(null)
  // Restablecer contraseña: primero el motivo; con éxito, el enlace nuevo (se muestra una sola vez)
  const [resetting, setResetting] = useState<{ user: User; invitation: Invitation | null } | null>(null)
  const [resetReason, setResetReason] = useState('')
  const resetErrors = fieldErrors(resetPassword.error)

  const filtered = useMemo(() => {
    const q = normalize(search.trim())
    return (users.data ?? []).filter(
      (u) =>
        (!q || normalize(`${u.nombre} ${u.email ?? ''}`).includes(q)) &&
        (!roleFilter || u.rol_global === roleFilter) &&
        (!deptFilter || u.departamentos.some((d) => String(d.id) === deptFilter)) &&
        (!statusFilter || matchesStatus(u, statusFilter as StatusFilter)),
    )
  }, [users.data, search, roleFilter, deptFilter, statusFilter])

  if (!allowed) return <NoAccess />

  function closeConfirm() {
    setConfirming(null)
    setActive.reset()
  }

  function onReissue(u: User) {
    setReissued({ invitation: null, nombre: u.nombre })
    reissue.mutate(u.id, { onSuccess: (invitation) => setReissued({ invitation, nombre: u.nombre }) })
  }

  function closeReissued() {
    setReissued(null)
    reissue.reset()
  }

  function closeReset() {
    setResetting(null)
    setResetReason('')
    resetPassword.reset()
  }

  function onConfirmReset(u: User) {
    resetPassword.mutate(
      { id: u.id, comentario: resetReason.trim() },
      { onSuccess: (invitation) => setResetting({ user: u, invitation }) },
    )
  }

  const rowActions = (u: User) =>
    u.gestionable ? (
      <Group gap="xs">
        <Button size="xs" variant="light" onClick={() => setEditing(u)}>
          Editar
        </Button>
        {u.activo && u.invitacion_pendiente && (
          <Button size="xs" variant="subtle" onClick={() => onReissue(u)}>
            Reemitir invitación
          </Button>
        )}
        {u.contrasena_restablecible && (
          <Button size="xs" variant="subtle" onClick={() => setResetting({ user: u, invitation: null })}>
            Restablecer contraseña
          </Button>
        )}
        {(u.activo ? u.desactivable : u.gestionable) && (
          <Button size="xs" variant="subtle" color={u.activo ? 'red' : undefined} onClick={() => setConfirming(u)}>
            {u.activo ? 'Desactivar' : 'Reactivar'}
          </Button>
        )}
      </Group>
    ) : null

  return (
    <Stack gap="md">
      <Group justify="space-between">
        <Title order={1} size="h2">
          Usuarios
        </Title>
        <Button onClick={() => setEditing('new')}>Nuevo usuario</Button>
      </Group>

      <SimpleGrid cols={{ base: 1, xs: 2, md: 4 }} spacing="sm">
        <TextInput
          label="Buscar"
          placeholder="Nombre o correo"
          value={search}
          onChange={(e) => setSearch(e.currentTarget.value)}
        />
        <Select
          label="Rol global"
          placeholder="Todos"
          clearable
          data={(Object.keys(GLOBAL_ROLE_LABEL) as GlobalRole[]).map((r) => ({ value: r, label: GLOBAL_ROLE_LABEL[r] }))}
          value={roleFilter}
          onChange={setRoleFilter}
        />
        <Select
          label="Departamento"
          placeholder="Todos"
          clearable
          searchable
          data={(departments.data ?? []).map((d) => ({ value: String(d.id), label: `${d.codigo} · ${d.nombre}` }))}
          value={deptFilter}
          onChange={setDeptFilter}
        />
        <Select
          label="Estado"
          placeholder="Todos"
          clearable
          data={STATUS_OPTIONS}
          value={statusFilter}
          onChange={setStatusFilter}
        />
      </SimpleGrid>

      {users.isPending && <Loader aria-label="Cargando" />}
      {users.isError && <ErrorAlert error={users.error} />}
      {users.data && (
        <Text size="sm" c="dimmed">
          {filtered.length === users.data.length
            ? `${users.data.length} usuarios`
            : `${filtered.length} de ${users.data.length} usuarios`}
        </Text>
      )}

      {filtered.length > 0 && (
        <>
          <Table visibleFrom="sm" striped highlightOnHover verticalSpacing="sm" bg="white">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Nombre</Table.Th>
                <Table.Th>Correo</Table.Th>
                <Table.Th>Rol global</Table.Th>
                <Table.Th>Departamentos</Table.Th>
                <Table.Th>Estado</Table.Th>
                <Table.Th aria-label="Acciones" />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {filtered.map((u) => (
                <Table.Tr key={u.id}>
                  <Table.Td fw={500}>{u.nombre}</Table.Td>
                  <Table.Td>{u.email ?? '—'}</Table.Td>
                  <Table.Td>{labelOf(GLOBAL_ROLE_LABEL, u.rol_global)}</Table.Td>
                  <Table.Td>
                    <Memberships user={u} />
                  </Table.Td>
                  <Table.Td>
                    <StatusBadge user={u} />
                  </Table.Td>
                  <Table.Td>{rowActions(u)}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>

          <Stack hiddenFrom="sm" gap="sm">
            {filtered.map((u) => (
              <Card key={u.id} withBorder padding="sm">
                <Group justify="space-between" wrap="nowrap" align="flex-start" mb={4}>
                  <div style={{ minWidth: 0 }}>
                    <Text fw={700} truncate="end">
                      {u.nombre}
                    </Text>
                    <Text size="sm" c="dimmed" truncate="end">
                      {u.email}
                    </Text>
                  </div>
                  <StatusBadge user={u} />
                </Group>
                <Text size="sm">{labelOf(GLOBAL_ROLE_LABEL, u.rol_global)}</Text>
                <Memberships user={u} />
                {u.gestionable && <Group mt="xs">{rowActions(u)}</Group>}
              </Card>
            ))}
          </Stack>
        </>
      )}
      {users.data && users.data.length > 0 && filtered.length === 0 && (
        <Text c="dimmed">Ningún usuario coincide con los filtros.</Text>
      )}

      <Modal
        opened={editing !== null}
        onClose={() => setEditing(null)}
        title={editing === 'new' ? 'Nuevo usuario' : 'Editar usuario'}
        fullScreen={fullScreen}
        size="lg"
      >
        {editing !== null && (
          <UserForm
            key={editing === 'new' ? 'new' : editing.id}
            user={editing === 'new' ? null : editing}
            permisos={me.permisos}
            onClose={() => setEditing(null)}
          />
        )}
      </Modal>

      <Modal
        opened={confirming !== null}
        onClose={closeConfirm}
        title={confirming?.activo ? 'Desactivar usuario' : 'Reactivar usuario'}
        fullScreen={fullScreen}
      >
        {confirming && (
          <Stack gap="sm">
            <Text size="sm" fw={500}>
              {confirming.nombre}
            </Text>
            <Text size="sm">
              {confirming.activo
                ? 'Desactivar cierra todas sus sesiones e invalida su invitación. No se puede si tiene acciones abiertas o es el último administrador.'
                : 'Reactivar le devuelve el acceso con sus roles actuales.'}
            </Text>
            <ErrorAlert error={setActive.error} title="No se pudo cambiar el estado" />
            <Group justify="flex-end">
              <Button variant="default" onClick={closeConfirm}>
                Cancelar
              </Button>
              <Button
                color={confirming.activo ? 'red' : undefined}
                loading={setActive.isPending}
                onClick={() =>
                  setActive.mutate({ id: confirming.id, activo: !confirming.activo }, { onSuccess: closeConfirm })
                }
              >
                {confirming.activo ? 'Desactivar' : 'Reactivar'}
              </Button>
            </Group>
          </Stack>
        )}
      </Modal>

      <Modal
        opened={resetting !== null}
        onClose={closeReset}
        title="Restablecer contraseña"
        fullScreen={fullScreen}
      >
        {resetting && !resetting.invitation && (
          <Stack gap="sm">
            <Text size="sm" fw={500}>
              {resetting.user.nombre}
            </Text>
            <Text size="sm">
              Su contraseña actual deja de servir y se cierran todas sus sesiones. Recibirás un enlace nuevo, personal y
              de un solo uso (vence en 72 h), para que cree otra contraseña.
            </Text>
            <Textarea
              label="Motivo"
              description="Queda en el historial. No escribas datos personales (salud, licencias…)."
              required
              autosize
              minRows={2}
              maxLength={500}
              value={resetReason}
              error={resetErrors.comentario}
              onChange={(e) => setResetReason(e.currentTarget.value)}
            />
            <ErrorAlert error={resetPassword.error} title="No se pudo restablecer la contraseña" />
            <Group justify="flex-end">
              <Button variant="default" onClick={closeReset}>
                Cancelar
              </Button>
              <Button
                color="red"
                loading={resetPassword.isPending}
                disabled={!resetReason.trim()}
                onClick={() => onConfirmReset(resetting.user)}
              >
                Restablecer contraseña
              </Button>
            </Group>
          </Stack>
        )}
        {resetting?.invitation && (
          <Stack gap="md">
            <InvitationLink invitation={resetting.invitation} nombre={resetting.user.nombre} />
            <Text size="sm" c="dimmed">
              Sus sesiones se cerraron y su contraseña anterior ya no sirve.
            </Text>
            <Group justify="flex-end">
              <Button onClick={closeReset}>Listo</Button>
            </Group>
          </Stack>
        )}
      </Modal>

      <Modal opened={reissued !== null} onClose={closeReissued} title="Nueva invitación" fullScreen={fullScreen}>
        {reissued && (
          <Stack gap="md">
            {reissue.isPending && <Loader aria-label="Emitiendo invitación" />}
            <ErrorAlert error={reissue.error} title="No se pudo reemitir la invitación" />
            {reissued.invitation && <InvitationLink invitation={reissued.invitation} nombre={reissued.nombre} />}
            {reissued.invitation && (
              <Text size="sm" c="dimmed">
                El enlace anterior ya no sirve.
              </Text>
            )}
            <Group justify="flex-end">
              <Button onClick={closeReissued}>Listo</Button>
            </Group>
          </Stack>
        )}
      </Modal>
    </Stack>
  )
}
