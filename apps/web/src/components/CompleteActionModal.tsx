import { Button, Group, Modal, Stack, Text, Textarea, TextInput } from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { useState } from 'react'

import { completionBody, NOTE_MAX } from '../completion'
import { type Action, useTransition } from '../plans'
import { ErrorAlert } from './ConflictDetails'

/**
 * «Marcar cumplida» (decisión del cliente, 2026-11-28): fecha de cumplimiento (vacía = hoy en la planta; la API
 * rechaza una futura o anterior al inicio del plan) y la nota opcional «Cómo se verificó». Quién puede hacerlo lo
 * decide la API (`pide_cumplimiento`); la UI solo ofrece el botón.
 */
export function CompleteActionModal({
  action,
  opened,
  onClose,
}: {
  action: Action
  opened: boolean
  onClose: () => void
}) {
  const fullScreen = useMediaQuery('(max-width: 36em)')
  return (
    <Modal opened={opened} onClose={onClose} title="Marcar cumplida" fullScreen={fullScreen}>
      {opened && <CompleteActionForm action={action} onClose={onClose} />}
    </Modal>
  )
}

function CompleteActionForm({ action, onClose }: { action: Action; onClose: () => void }) {
  const transition = useTransition()
  const [fecha, setFecha] = useState('')
  const [nota, setNota] = useState('')
  return (
    <Stack gap="sm">
      <Text size="sm">
        Acción n.º {action.seq}: <b>{action.accion}</b>
      </Text>
      <Text size="sm">La acción queda completada, con avance 100 %.</Text>
      <TextInput
        type="date"
        label="Fecha de cumplimiento"
        description="Cuándo se cumplió (cuenta para «a tiempo» o «tarde»). Si la dejas vacía, se usa la fecha de hoy."
        value={fecha}
        onChange={(e) => setFecha(e.currentTarget.value)}
      />
      <Textarea
        label="Cómo se verificó (opcional)"
        description={`Por ejemplo: «Confirmado por correo del jefe del departamento». No escribas datos personales (salud, maternidad…). Máximo ${NOTE_MAX} caracteres.`}
        autosize
        minRows={2}
        maxLength={NOTE_MAX}
        value={nota}
        onChange={(e) => setNota(e.currentTarget.value)}
      />
      <Text size="xs" c="dimmed" ta="right" aria-live="polite">
        {nota.length} / {NOTE_MAX}
      </Text>
      <ErrorAlert error={transition.error} title="No se pudo marcar como cumplida" />
      <Group justify="flex-end">
        <Button variant="default" onClick={onClose}>
          Volver
        </Button>
        <Button
          loading={transition.isPending}
          onClick={() =>
            transition.mutate(
              { id: action.id, destino: 'completada', cumplimiento: completionBody(fecha, nota) },
              { onSuccess: onClose },
            )
          }
        >
          Marcar cumplida
        </Button>
      </Group>
    </Stack>
  )
}
