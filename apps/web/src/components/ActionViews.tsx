import { Anchor, Badge, Button, Card, Divider, Group, Progress, Stack, Table, Text } from '@mantine/core'
import type { ReactNode } from 'react'
import { Link } from 'react-router'

import { useEvidencesEnabled } from '../auth'
import { FULL_BADGE } from '../badges'

import {
  ACTION_STATUS_COLOR,
  ACTION_STATUS_LABEL,
  FINDING_TYPE_LABEL,
  formatDate,
  formatPct,
  labelOf,
  PRIORITY_LABEL,
} from '../labels'
import type { Action, ActionWithPlan } from '../plans'
import { ActionStatusButtons } from './ActionStatusButtons'
import { ConditionBadge } from './ConditionBadge'
import { EvidenceSection } from './EvidenceSection'
import { ProgressBar, ProgressControl } from './ProgressControl'

/** Estado de la acción (lo registra una persona). La condición la calcula la API (ConditionBadge). */
export function ActionStatusBadge({ estado }: { estado: string }) {
  return (
    <Badge color={ACTION_STATUS_COLOR[estado] ?? 'gray'} variant="light" styles={FULL_BADGE}>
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

/** Todos los campos de una acción, sus evidencias, su avance y sus cambios de estado (modal de detalle): quien
 * aprueba tiene la evidencia a la vista antes de los botones de aprobar o rechazar. */
export function ActionDetail({ action, onEdit }: { action: Action; onEdit?: () => void }) {
  const rescheduled = action.fecha_limite !== action.fecha_limite_original
  const evidences = useEvidencesEnabled()
  return (
    <Stack gap="sm">
      <Group justify="space-between">
        <Group gap="xs">
          <ConditionBadge condicion={action.condicion} dias={action.dias_restantes} />
          <ActionStatusBadge estado={action.estado} />
        </Group>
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
      {(action.area || action.distrito || action.finca || action.categoria) && (
        <Group gap="xl">
          {action.area && <Field label="Área">{action.area}</Field>}
          {action.distrito && <Field label="Distrito">{action.distrito}</Field>}
          {action.finca && <Field label="Finca">{action.finca}</Field>}
          {action.categoria && <Field label="Categoría">{action.categoria}</Field>}
        </Group>
      )}
      <Group gap="xl">
        <Field label="Inicio">{formatDate(action.fecha_inicio)}</Field>
        <Field label="Fecha límite">{formatDate(action.fecha_limite)}</Field>
        {action.pasa_fin_plan && (
          <Field label="Aviso">
            <Text span size="sm" c="orange.8">
              Posterior a la finalización del plan
            </Text>
          </Field>
        )}
        {rescheduled && <Field label="Fecha límite original">{formatDate(action.fecha_limite_original)}</Field>}
        {action.fecha_envio && <Field label="Enviada a revisión">{formatDate(action.fecha_envio)}</Field>}
        {action.fecha_cierre && <Field label="Cumplida el">{formatDate(action.fecha_cierre)}</Field>}
      </Group>
      {action.nota_cumplimiento && <Field label="Cómo se verificó">{action.nota_cumplimiento}</Field>}
      <Divider />
      {evidences && (
        <>
          <EvidenceSection action={action} />
          <Divider />
        </>
      )}
      <Text size="xs" c="dimmed" fw={500}>
        Avance
      </Text>
      <ProgressControl action={action} />
      <ExpectedProgress action={action} />
      <ActionStatusButtons action={action} size="sm" />
    </Stack>
  )
}

/** Avance esperado por el tiempo transcurrido (columna K del Excel); solo en acciones abiertas. */
function ExpectedProgress({ action }: { action: Action }) {
  if (action.avance_esperado === null) return null
  return (
    <Text size="xs" c="dimmed">
      Esperado a la fecha: {formatPct(action.avance_esperado)}
    </Text>
  )
}

/** "40 % (esperado 70 %)" en la tabla: avance real y esperado; el esperado solo en acciones abiertas. */
function ProgressCell({ action }: { action: Action }) {
  if (action.avance_esperado === null) return <ProgressBar value={action.avance} />
  const real = action.avance
  const expected = formatPct(action.avance_esperado)
  return (
    <Stack gap={2} miw={140}>
      {real !== null && <Progress value={real} color="verde.7" aria-label={`Avance ${real} %, esperado ${expected}`} />}
      <Text size="sm" style={{ whiteSpace: 'nowrap' }}>
        {real === null ? '—' : `${real} %`}{' '}
        <Text span size="xs" c="dimmed">
          (esperado {expected})
        </Text>
      </Text>
    </Stack>
  )
}

/** Tabla de escritorio del detalle del plan: #, acción, responsable, fecha límite, condición, estado y avance. */
export function ActionTable({ actions, onOpen }: { actions: Action[]; onOpen: (a: Action) => void }) {
  return (
    <Table visibleFrom="md" striped highlightOnHover verticalSpacing="sm" bg="white">
      <Table.Thead>
        <Table.Tr>
          <Table.Th w={40}>#</Table.Th>
          <Table.Th>Acción</Table.Th>
          <Table.Th>Responsable</Table.Th>
          <Table.Th>Fecha límite</Table.Th>
          <Table.Th>Condición</Table.Th>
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
              <ConditionBadge condicion={a.condicion} dias={a.dias_restantes} />
            </Table.Td>
            <Table.Td>
              <ActionStatusBadge estado={a.estado} />
            </Table.Td>
            <Table.Td>
              <ProgressCell action={a} />
            </Table.Td>
            <Table.Td>
              <ActionStatusButtons action={a} row />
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
  const evidences = useEvidencesEnabled()
  return (
    <Card withBorder padding="sm">
      <Stack gap={6}>
        {/* Chips en su propia fila con salto de línea: completos también a 390 px (antes se recortaban, «En r…») */}
        <Group justify="space-between" wrap="wrap" align="flex-start" gap={6}>
          <Text size="xs" c="dimmed" miw={0}>
            {plan ? (
              <Anchor component={Link} to={`/planes/${plan.id}`} size="xs">
                {plan.departamento.codigo} · {plan.titulo}
              </Anchor>
            ) : null}
            {plan ? ' · ' : ''}Acción n.º {action.seq}
          </Text>
          <Group gap={4} wrap="wrap">
            <ConditionBadge condicion={action.condicion} dias={action.dias_restantes} />
            <ActionStatusBadge estado={action.estado} />
          </Group>
        </Group>
        <Text size="sm" fw={500} lineClamp={3}>
          {action.accion}
        </Text>
        <Text size="sm" c="dimmed">
          {action.responsable?.nombre ?? 'Sin asignar'} · vence {formatDate(action.fecha_limite)}
        </Text>
        <ProgressControl action={action} />
        <ExpectedProgress action={action} />
        <Group justify="space-between" gap="xs">
          <ActionStatusButtons action={action} row />
          {onOpen ? (
            <Button size="xs" variant="subtle" onClick={onOpen}>
              Ver detalle
            </Button>
          ) : (
            plan && (
              <Button size="xs" variant="subtle" component={Link} to={`/planes/${plan.id}?accion=${action.id}`}>
                {evidences && action.evidencias.length
                  ? `Ver detalle y evidencias (${action.evidencias.length})`
                  : 'Ver detalle'}
              </Button>
            )
          )}
        </Group>
      </Stack>
    </Card>
  )
}
