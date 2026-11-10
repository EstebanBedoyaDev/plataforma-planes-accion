import { Anchor, Badge, Button, Card, Divider, Group, Stack, Table, Text } from '@mantine/core'
import type { ReactNode } from 'react'
import { Link } from 'react-router'

import {
  ACTION_STATUS_COLOR,
  ACTION_STATUS_LABEL,
  FINDING_TYPE_LABEL,
  formatDate,
  labelOf,
  PRIORITY_LABEL,
} from '../labels'
import type { Action, ActionWithPlan } from '../plans'
import { ActionStatusButtons } from './ActionStatusButtons'
import { ProgressBar, ProgressControl } from './ProgressControl'

/** Estado de la acción (lo registra una persona). La condición —al día, vencida…— llega en el sprint 2. */
export function ActionStatusBadge({ estado }: { estado: string }) {
  return (
    <Badge color={ACTION_STATUS_COLOR[estado] ?? 'gray'} variant="light">
      {labelOf(ACTION_STATUS_LABEL, estado)}
    </Badge>
  )
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <Text size="xs" c="dimmed" fw={500}>
        {label}
      </Text>
      <Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>
        {children}
      </Text>
    </div>
  )
}

/** Todos los campos de una acción, su avance y sus cambios de estado (para el modal de detalle). */
export function ActionDetail({ action, onEdit }: { action: Action; onEdit?: () => void }) {
  const rescheduled = action.fecha_limite !== action.fecha_limite_original
  return (
    <Stack gap="sm">
      <Group justify="space-between">
        <ActionStatusBadge estado={action.estado} />
        {onEdit && action.editable && (
          <Button size="xs" variant="light" onClick={onEdit}>
            Editar
          </Button>
        )}
      </Group>
      {action.hallazgo && <Field label="Hallazgo">{action.hallazgo}</Field>}
      <Field label="Acción">{action.accion}</Field>
      {action.evidencia_esperada && <Field label="Evidencia esperada">{action.evidencia_esperada}</Field>}
      <Group gap="xl">
        <Field label="Tipo">{action.tipo_hallazgo ? labelOf(FINDING_TYPE_LABEL, action.tipo_hallazgo) : '—'}</Field>
        <Field label="Prioridad">{labelOf(PRIORITY_LABEL, action.prioridad)}</Field>
        <Field label="Responsable">{action.responsable?.nombre ?? 'Sin asignar'}</Field>
      </Group>
      <Group gap="xl">
        <Field label="Inicio">{formatDate(action.fecha_inicio)}</Field>
        <Field label="Fecha límite">{formatDate(action.fecha_limite)}</Field>
        {rescheduled && <Field label="Fecha límite original">{formatDate(action.fecha_limite_original)}</Field>}
        {action.fecha_envio && <Field label="Enviada a revisión">{formatDate(action.fecha_envio)}</Field>}
        {action.fecha_cierre && <Field label="Completada">{formatDate(action.fecha_cierre)}</Field>}
      </Group>
      <Divider />
      <Text size="xs" c="dimmed" fw={500}>
        Avance
      </Text>
      <ProgressControl action={action} />
      <ActionStatusButtons action={action} size="sm" />
    </Stack>
  )
}

/** Tabla de escritorio del detalle del plan: #, acción, responsable, fecha límite, estado y avance. */
export function ActionTable({ actions, onOpen }: { actions: Action[]; onOpen: (a: Action) => void }) {
  return (
    <Table visibleFrom="md" striped highlightOnHover verticalSpacing="sm" bg="white">
      <Table.Thead>
        <Table.Tr>
          <Table.Th w={40}>#</Table.Th>
          <Table.Th>Acción</Table.Th>
          <Table.Th>Responsable</Table.Th>
          <Table.Th>Fecha límite</Table.Th>
          <Table.Th>Estado</Table.Th>
          <Table.Th>Avance</Table.Th>
          <Table.Th aria-label="Cambios de estado" />
        </Table.Tr>
      </Table.Thead>
      <Table.Tbody>
        {actions.map((a) => (
          <Table.Tr key={a.id}>
            <Table.Td>{a.seq}</Table.Td>
            <Table.Td maw={380}>
              <Anchor component="button" type="button" size="sm" ta="left" onClick={() => onOpen(a)} lineClamp={2}>
                {a.accion}
              </Anchor>
            </Table.Td>
            <Table.Td>{a.responsable?.nombre ?? <Text size="sm" c="dimmed">Sin asignar</Text>}</Table.Td>
            <Table.Td style={{ whiteSpace: 'nowrap' }}>{formatDate(a.fecha_limite)}</Table.Td>
            <Table.Td>
              <ActionStatusBadge estado={a.estado} />
            </Table.Td>
            <Table.Td>
              <ProgressBar value={a.avance} />
            </Table.Td>
            <Table.Td>
              <ActionStatusButtons action={a} />
            </Table.Td>
          </Table.Tr>
        ))}
      </Table.Tbody>
    </Table>
  )
}

/** Tarjeta (celular y página de inicio): resumen, avance y cambios de estado. */
export function ActionCard({ action, onOpen }: { action: Action | ActionWithPlan; onOpen?: () => void }) {
  const plan = 'plan' in action ? action.plan : null
  return (
    <Card withBorder padding="sm">
      <Stack gap={6}>
        <Group justify="space-between" wrap="nowrap" align="flex-start">
          <Text size="xs" c="dimmed">
            {plan ? (
              <Anchor component={Link} to={`/planes/${plan.id}`} size="xs">
                {plan.departamento.codigo} · {plan.titulo}
              </Anchor>
            ) : null}
            {plan ? ' · ' : ''}Acción n.º {action.seq}
          </Text>
          <ActionStatusBadge estado={action.estado} />
        </Group>
        <Text size="sm" fw={500} lineClamp={3}>
          {action.accion}
        </Text>
        <Text size="sm" c="dimmed">
          {action.responsable?.nombre ?? 'Sin asignar'} · vence {formatDate(action.fecha_limite)}
        </Text>
        <ProgressControl action={action} />
        <Group justify="space-between" gap="xs">
          <ActionStatusButtons action={action} />
          {onOpen && (
            <Button size="xs" variant="subtle" onClick={onOpen}>
              Ver detalle
            </Button>
          )}
        </Group>
      </Stack>
    </Card>
  )
}
