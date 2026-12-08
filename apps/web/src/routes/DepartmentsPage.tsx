import {
  Badge,
  Button,
  Card,
  Group,
  Loader,
  Modal,
  NumberInput,
  SegmentedControl,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { type FormEvent, useState } from 'react'
import { useOutletContext } from 'react-router'

import type { Me } from '../auth'
import { ErrorAlert } from '../components/ConflictDetails'
import { NoAccess } from '../components/NoAccess'
import {
  type Department,
  type DepartmentKind,
  useCreateDepartment,
  useDepartments,
  useUpdateDepartment,
} from '../departments'
import { fieldErrors } from '../fieldErrors'
import { DEPARTMENT_KIND_LABEL } from '../labels'

// Días de aviso vacío = no se envía y la API aplica el valor por defecto de la planta (sin número fijo aquí)
const EMPTY: { codigo: string; nombre: string; sede: string; dias_aviso: number | ''; tipo: DepartmentKind } = {
  codigo: '',
  nombre: '',
  sede: '',
  dias_aviso: '',
  tipo: 'areas',
}

const KIND_OPTIONS = (['areas', 'infraestructura'] as const).map((k) => ({ value: k, label: DEPARTMENT_KIND_LABEL[k] }))

function DepartmentForm({ department, onClose }: { department: Department | null; onClose: () => void }) {
  const create = useCreateDepartment()
  const update = useUpdateDepartment()
  const mutation = department ? update : create
  const [form, setForm] = useState(
    department
      ? {
          codigo: department.codigo,
          nombre: department.nombre,
          sede: department.sede ?? '',
          dias_aviso: department.dias_aviso,
          tipo: department.tipo,
        }
      : EMPTY,
  )
  const errors = fieldErrors(mutation.error)
  const systemKind = form.tipo === 'contratistas'

  function onSubmit(e: FormEvent) {
    e.preventDefault()
    if (department && form.dias_aviso === '') return // al editar es obligatorio (el botón ya está deshabilitado)
    const { dias_aviso, tipo, ...rest } = form
    const body = {
      ...rest,
      sede: form.sede.trim() || null,
      ...(dias_aviso === '' ? {} : { dias_aviso }),
      ...(systemKind ? {} : { tipo }), // el tipo de compromisos lo maneja el sistema
    }
    if (department) update.mutate({ id: department.id, ...body }, { onSuccess: onClose })
    else create.mutate(body, { onSuccess: onClose })
  }

  return (
    <form onSubmit={onSubmit} noValidate>
      <Stack gap="sm">
        <ErrorAlert error={mutation.error} />
        <TextInput
          label="Código"
          description="Corto, p. ej. RH o SSO"
          required
          maxLength={20}
          value={form.codigo}
          error={errors.codigo}
          onChange={(e) => setForm({ ...form, codigo: e.currentTarget.value })}
        />
        <TextInput
          label="Nombre"
          required
          maxLength={120}
          value={form.nombre}
          error={errors.nombre}
          onChange={(e) => setForm({ ...form, nombre: e.currentTarget.value })}
        />
        <TextInput
          label="Sede"
          maxLength={120}
          value={form.sede}
          error={errors.sede}
          onChange={(e) => setForm({ ...form, sede: e.currentTarget.value })}
        />
        <NumberInput
          label="Días de aviso"
          description={
            department
              ? 'Desde cuántos días antes del vencimiento la acción se marca «por vencer»'
              : 'Desde cuántos días antes del vencimiento la acción se marca «por vencer». Vacío: valor por defecto de la planta'
          }
          min={0}
          max={365}
          allowDecimal={false}
          value={form.dias_aviso}
          required={department !== null}
          error={errors.dias_aviso ?? (department && form.dias_aviso === '' ? 'Indica los días de aviso' : undefined)}
          onChange={(v) => setForm({ ...form, dias_aviso: typeof v === 'number' ? v : '' })}
        />
        <Stack gap={4}>
          <Text size="sm" fw={500} id="tipo-departamento">
            Tablero
          </Text>
          {systemKind ? (
            <Text size="sm" aria-labelledby="tipo-departamento">
              {DEPARTMENT_KIND_LABEL.contratistas}: lo maneja el sistema y sus planes no cuentan en los indicadores.
            </Text>
          ) : (
            <>
              <SegmentedControl
                aria-labelledby="tipo-departamento"
                data={KIND_OPTIONS}
                value={form.tipo}
                onChange={(v) => setForm({ ...form, tipo: v as DepartmentKind })}
              />
              <Text size="xs" c="dimmed">
                Dónde salen sus planes: «Indicadores – Áreas» o «Indicadores – Infraestructura» (con distrito, finca y
                categoría).
              </Text>
            </>
          )}
        </Stack>
        <Group justify="flex-end" mt="xs">
          <Button variant="default" onClick={onClose}>
            Cancelar
          </Button>
          <Button type="submit" loading={mutation.isPending} disabled={!form.codigo.trim() || !form.nombre.trim() || (department !== null && form.dias_aviso === '')}>
            {department ? 'Guardar cambios' : 'Crear departamento'}
          </Button>
        </Group>
      </Stack>
    </form>
  )
}

function StatusBadge({ activo }: { activo: boolean }) {
  return (
    <Badge color={activo ? 'verde' : 'gray'} variant="light">
      {activo ? 'Activo' : 'Inactivo'}
    </Badge>
  )
}

export function DepartmentsPage() {
  const me = useOutletContext<Me>()
  const allowed = me.permisos.gestionar_departamentos
  const list = useDepartments(allowed)
  const toggle = useUpdateDepartment()
  const fullScreen = useMediaQuery('(max-width: 36em)')
  const [editing, setEditing] = useState<Department | 'new' | null>(null)
  const [confirming, setConfirming] = useState<Department | null>(null)

  if (!allowed) return <NoAccess />

  function closeConfirm() {
    setConfirming(null)
    toggle.reset()
  }

  const actions = (d: Department) => (
    <Group gap="xs" wrap="nowrap">
      <Button size="xs" variant="light" onClick={() => setEditing(d)}>
        Editar
      </Button>
      <Button size="xs" variant="subtle" color={d.activo ? 'red' : undefined} onClick={() => setConfirming(d)}>
        {d.activo ? 'Desactivar' : 'Reactivar'}
      </Button>
    </Group>
  )

  return (
    <Stack gap="md">
      <Group justify="space-between">
        <Title order={1} size="h2">
          Departamentos
        </Title>
        <Button onClick={() => setEditing('new')}>Nuevo departamento</Button>
      </Group>

      {list.isPending && <Loader aria-label="Cargando" />}
      {list.isError && <ErrorAlert error={list.error} />}
      {list.data && list.data.length === 0 && <Text c="dimmed">Aún no hay departamentos.</Text>}

      {list.data && list.data.length > 0 && (
        <>
          <Table visibleFrom="sm" striped highlightOnHover verticalSpacing="sm" bg="white">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Código</Table.Th>
                <Table.Th>Nombre</Table.Th>
                <Table.Th>Sede</Table.Th>
                <Table.Th>Días de aviso</Table.Th>
                <Table.Th>Tablero</Table.Th>
                <Table.Th>Estado</Table.Th>
                <Table.Th aria-label="Acciones" />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {list.data.map((d) => (
                <Table.Tr key={d.id}>
                  <Table.Td fw={700}>{d.codigo}</Table.Td>
                  <Table.Td>{d.nombre}</Table.Td>
                  <Table.Td>{d.sede ?? '—'}</Table.Td>
                  <Table.Td>{d.dias_aviso}</Table.Td>
                  <Table.Td>{DEPARTMENT_KIND_LABEL[d.tipo] ?? d.tipo}</Table.Td>
                  <Table.Td>
                    <StatusBadge activo={d.activo} />
                  </Table.Td>
                  <Table.Td>{actions(d)}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>

          <Stack hiddenFrom="sm" gap="sm">
            {list.data.map((d) => (
              <Card key={d.id} withBorder padding="sm">
                <Group justify="space-between" wrap="nowrap" mb={4}>
                  <Text fw={700}>
                    {d.codigo} · {d.nombre}
                  </Text>
                  <StatusBadge activo={d.activo} />
                </Group>
                <Text size="sm" c="dimmed" mb="xs">
                  {d.sede ? `Sede: ${d.sede} · ` : ''}Días de aviso: {d.dias_aviso} · Tablero: {DEPARTMENT_KIND_LABEL[d.tipo] ?? d.tipo}
                </Text>
                {actions(d)}
              </Card>
            ))}
          </Stack>
        </>
      )}

      <Modal
        opened={editing !== null}
        onClose={() => setEditing(null)}
        title={editing === 'new' ? 'Nuevo departamento' : 'Editar departamento'}
        fullScreen={fullScreen}
      >
        {editing !== null && (
          <DepartmentForm
            key={editing === 'new' ? 'new' : editing.id}
            department={editing === 'new' ? null : editing}
            onClose={() => setEditing(null)}
          />
        )}
      </Modal>

      <Modal
        opened={confirming !== null}
        onClose={closeConfirm}
        title={confirming?.activo ? 'Desactivar departamento' : 'Reactivar departamento'}
        fullScreen={fullScreen}
      >
        {confirming && (
          <Stack gap="sm">
            {confirming.activo ? (
              <Text size="sm">
                ¿Desactivar <b>{confirming.nombre}</b>? No se podrá si tiene planes sin cerrar o acciones abiertas.
              </Text>
            ) : (
              <Text size="sm">
                ¿Reactivar <b>{confirming.nombre}</b>?
              </Text>
            )}
            <ErrorAlert error={toggle.error} title="No se pudo cambiar el estado" />
            <Group justify="flex-end">
              <Button variant="default" onClick={closeConfirm}>
                Cancelar
              </Button>
              <Button
                color={confirming.activo ? 'red' : undefined}
                loading={toggle.isPending}
                onClick={() =>
                  toggle.mutate({ id: confirming.id, activo: !confirming.activo }, { onSuccess: closeConfirm })
                }
              >
                {confirming.activo ? 'Desactivar' : 'Reactivar'}
              </Button>
            </Group>
          </Stack>
        )}
      </Modal>
    </Stack>
  )
}
