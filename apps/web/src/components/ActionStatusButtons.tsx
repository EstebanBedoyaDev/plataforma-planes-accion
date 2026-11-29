import { Button, Group, Modal, Stack, Text, Textarea } from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { useState } from 'react'

import { useEvidencesEnabled } from '../auth'
import { fieldErrors } from '../fieldErrors'
import { ACTION_STATUS_LABEL, isDestructiveTransition, labelOf, transitionLabel } from '../labels'
import { type Action, useTransition } from '../plans'
import { CompleteActionModal } from './CompleteActionModal'
import { ErrorAlert } from './ConflictDetails'

type Option = Action['transiciones_disponibles'][number]

const HELP: Record<string, string> = {
  Aprobar: 'La evidencia pendiente queda aprobada y la acción, completada.',
  Rechazar: 'La evidencia pendiente queda rechazada y la acción vuelve a «En progreso». Explica qué falta.',
  Devolver: 'La acción vuelve a «En progreso». Explica qué falta.',
  'Cancelar acción': 'La acción deja de contar en los indicadores.',
  Reabrir: 'La acción vuelve a «En progreso» y deja de contar como completada.',
  Reactivar: 'La acción vuelve a «Pendiente».',
}

/** Un botón por transición que la API ofrece para el usuario actual; confirmación con comentario, o fecha y nota
 * al marcarla cumplida (`pide_cumplimiento`). */
export function ActionStatusButtons({ action, size = 'xs' }: { action: Action; size?: 'xs' | 'sm' }) {
  const transition = useTransition()
  const evidences = useEvidencesEnabled()
  const fullScreen = useMediaQuery('(max-width: 36em)')
  const [option, setOption] = useState<Option | null>(null)
  const [comment, setComment] = useState('')
  const errors = fieldErrors(transition.error)

  if (!action.transiciones_disponibles.length) return null

  function close() {
    setOption(null)
    setComment('')
    transition.reset()
  }

  const label = (t: Option) => transitionLabel(action.estado, t.destino, { markDone: t.pide_cumplimiento, evidences })
  const markDone = option?.pide_cumplimiento === true

  return (
    <>
      <Group gap={6}>
        {action.transiciones_disponibles.map((t) => (
          <Button
            key={t.destino}
            size={size}
            variant={isDestructiveTransition(action.estado, t.destino) ? 'light' : 'filled'}
            color={isDestructiveTransition(action.estado, t.destino) ? 'red' : undefined}
            onClick={() => setOption(t)}
          >
            {label(t)}
          </Button>
        ))}
      </Group>
      <CompleteActionModal action={action} opened={markDone} onClose={close} />
      <Modal
        opened={option !== null && !markDone}
        onClose={close}
        title={option ? label(option) : ''}
        fullScreen={fullScreen}
      >
        {option && (
          <Stack gap="sm">
            <Text size="sm">
              Acción n.º {action.seq}: <b>{action.accion}</b>
            </Text>
            <Text size="sm">
              Pasará de «{labelOf(ACTION_STATUS_LABEL, action.estado)}» a «
              {labelOf(ACTION_STATUS_LABEL, option.destino)}». {HELP[label(option)] ?? ''}
              {evidences && option.destino === 'cancelada' ? ' Si tiene evidencia pendiente, queda rechazada.' : ''}
            </Text>
            <Textarea
              label={option.comentario_obligatorio ? 'Comentario' : 'Comentario (opcional)'}
              description="Queda en el historial de la acción"
              required={option.comentario_obligatorio}
              autosize
              minRows={2}
              maxLength={2000}
              value={comment}
              error={errors.comentario}
              onChange={(e) => setComment(e.currentTarget.value)}
            />
            <ErrorAlert error={transition.error} title="No se pudo cambiar el estado" />
            <Group justify="flex-end">
              <Button variant="default" onClick={close}>
                Volver
              </Button>
              <Button
                color={isDestructiveTransition(action.estado, option.destino) ? 'red' : undefined}
                loading={transition.isPending}
                disabled={option.comentario_obligatorio && !comment.trim()}
                onClick={() =>
                  transition.mutate(
                    { id: action.id, destino: option.destino, comentario: comment.trim() || undefined },
                    { onSuccess: close },
                  )
                }
              >
                {label(option)}
              </Button>
            </Group>
          </Stack>
        )}
      </Modal>
    </>
  )
}
