import { Alert, Button, Group, Modal, Stack, Text, Textarea, TextInput } from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { useState } from 'react'

import { fieldErrors } from '../fieldErrors'
import { formatDate } from '../labels'
import { type Action, useRescheduleActions } from '../plans'
import { actionsText, changingCount, rescheduleTargets } from '../reschedule'
import { ErrorAlert } from './ConflictDetails'

const REASON_MAX = 1000

/**
 * «Reprogramar» (decisión del cliente, 2026-12-05): la misma fecha límite y el mismo motivo para las acciones abiertas
 * que se ven con los filtros actuales. Cada una queda como un cambio de fecha normal (motivo en audit_log, fecha
 * original intacta). Si la API ofrece el botón lo dice `reprogramable`; qué acciones entran, su `editable`.
 */
export function RescheduleModal({
  planId,
  planEnd,
  shown,
  opened,
  onClose,
}: {
  planId: number
  planEnd: string | null
  shown: Action[]
  opened: boolean
  onClose: () => void
}) {
  const fullScreen = useMediaQuery('(max-width: 36em)')
  return (
    <Modal opened={opened} onClose={onClose} title="Reprogramar acciones" fullScreen={fullScreen}>
      {opened && <RescheduleForm planId={planId} planEnd={planEnd} shown={shown} onClose={onClose} />}
    </Modal>
  )
}

function RescheduleForm({
  planId,
  planEnd,
  shown,
  onClose,
}: {
  planId: number
  planEnd: string | null
  shown: Action[]
  onClose: () => void
}) {
  const reschedule = useRescheduleActions(planId)
  // Se fija al abrir: si la lista cambia mientras el modal está abierto, se reprograma lo que el usuario vio.
  const [{ targets, excluded }] = useState(() => rescheduleTargets(shown))
  const [fecha, setFecha] = useState('')
  const [motivo, setMotivo] = useState('')
  const errors = fieldErrors(reschedule.error)
  const changing = changingCount(targets, fecha)
  const pastPlanEnd = planEnd !== null && fecha !== '' && fecha > planEnd

  return (
    <Stack gap="sm">
      <Text size="sm">
        Se reprogramarán <b>{actionsText(targets.length)}</b> que se ven con los filtros actuales.
        {excluded.length > 0 &&
          ` Quedan fuera ${actionsText(excluded.length)} (completadas, canceladas o que no puedes editar).`}
      </Text>
      <Text size="sm" c="dimmed">
        Cada acción conserva su fecha límite original y el cambio queda registrado con el motivo. Cada responsable
        recibe un solo aviso.
      </Text>
      <TextInput
        type="date"
        label="Nueva fecha límite"
        required
        value={fecha}
        error={errors.fecha_limite}
        onChange={(e) => setFecha(e.currentTarget.value)}
      />
      {fecha !== '' && changing < targets.length && (
        <Text size="xs" c="dimmed">
          {actionsText(targets.length - changing)} ya {targets.length - changing === 1 ? 'tiene' : 'tienen'} esa
          fecha y no {targets.length - changing === 1 ? 'cambia' : 'cambian'}.
        </Text>
      )}
      {pastPlanEnd && planEnd && (
        <Alert color="yellow" variant="light" p="xs">
          <Text size="sm">
            La fecha es posterior a la finalización del plan ({formatDate(planEnd)}). Se puede guardar así, pero las
            acciones terminarían fuera del plan.
          </Text>
        </Alert>
      )}
      <Textarea
        label="Motivo del cambio de fecha"
        required
        autosize
        minRows={2}
        maxLength={REASON_MAX}
        value={motivo}
        error={errors.motivo}
        onChange={(e) => setMotivo(e.currentTarget.value)}
      />
      <Text size="xs" c="dimmed" ta="right" aria-live="polite">
        {motivo.length} / {REASON_MAX}
      </Text>
      <ErrorAlert error={reschedule.error} title="No se pudo reprogramar" />
      <Group justify="flex-end">
        <Button variant="default" onClick={onClose}>
          Volver
        </Button>
        <Button
          loading={reschedule.isPending}
          disabled={fecha === '' || changing === 0 || motivo.trim() === ''}
          onClick={() =>
            reschedule.mutate(
              { acciones: targets.map((a) => a.id), fecha_limite: fecha, motivo: motivo.trim() },
              { onSuccess: onClose },
            )
          }
        >
          Reprogramar {actionsText(changing)}
        </Button>
      </Group>
    </Stack>
  )
}
