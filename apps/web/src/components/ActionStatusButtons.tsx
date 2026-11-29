import { ActionIcon, Button, Group, Menu, Modal, Stack, Text, Textarea } from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { IconDots } from '@tabler/icons-react'
import { useState } from 'react'

import { useEvidencesEnabled } from '../auth'
import { splitTransitions } from '../completion'
import { fieldErrors } from '../fieldErrors'
import { ACTION_STATUS_LABEL, isDestructiveTransition, labelOf, transitionLabel } from '../labels'
import { type Action, useTransition } from '../plans'
import { CompleteActionModal } from './CompleteActionModal'
import { ErrorAlert } from './ConflictDetails'

type Option = Action['transiciones_disponibles'][number]

const HELP: Record<string, string> = {
  Aprobar: 'La evidencia pendiente queda aprobada y la acción, completada.',
  Rechazar: 'La evidencia pendiente queda rechazada y la acción vuelve a «En proceso». Explica qué falta.',
  Devolver: 'La acción vuelve a «En proceso». Explica qué falta.',
  'Cancelar acción': 'La acción deja de contar en los indicadores.',
  Reabrir: 'La acción vuelve a «En proceso» y deja de contar como completada.',
  Reactivar: 'La acción vuelve a «Pendiente».',
}

/** Las transiciones que la API ofrece al usuario actual; confirmación con comentario, o fecha y nota al marcarla
 * cumplida (`pide_cumplimiento`). En el detalle, un botón por transición; en una fila de la lista (`row`), solo la
 * principal («Marcar cumplida» o «Reabrir») y las demás en el menú «⋯», con la misma confirmación. */
export function ActionStatusButtons({
  action,
  size = 'xs',
  row = false,
}: {
  action: Action
  size?: 'xs' | 'sm'
  row?: boolean
}) {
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
  const split = splitTransitions(action.estado, action.transiciones_disponibles)
  const shown = row ? (split.primary ? [split.primary] : []) : action.transiciones_disponibles
  const inMenu = row ? split.rest : []

  return (
    <>
      <Group gap={6} wrap="nowrap">
        {shown.map((t) => (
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
        {inMenu.length > 0 && (
          <Menu position="bottom-end" withinPortal>
            <Menu.Target>
              <ActionIcon variant="subtle" color="gray" size="md" aria-label={`Más acciones de la acción n.º ${action.seq}`}>
                <IconDots size={18} aria-hidden />
              </ActionIcon>
            </Menu.Target>
            <Menu.Dropdown>
              {inMenu.map((t) => (
                <Menu.Item
                  key={t.destino}
                  // rojo 9: texto pequeño sobre blanco con contraste AA (el rojo 6 por defecto no llega)
                  color={isDestructiveTransition(action.estado, t.destino) ? 'red.9' : undefined}
                  onClick={() => setOption(t)}
                >
                  {label(t)}
                </Menu.Item>
              ))}
            </Menu.Dropdown>
          </Menu>
        )}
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
