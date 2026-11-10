import { Button, Group, Modal, Stack, Text, Textarea } from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { useState } from 'react'

import { fieldErrors } from '../fieldErrors'
import { labelOf, PLAN_STATUS_LABEL, planTransitionLabel } from '../labels'
import { type Plan, useUpdatePlan } from '../plans'
import { ErrorAlert } from './ConflictDetails'

type Option = Plan['transiciones_disponibles'][number]

const HELP: Record<string, string> = {
  activo: 'Sus acciones podrán cambiar de estado.',
  cerrado: 'Solo se puede cerrar si todas sus acciones están completadas o canceladas. Un plan cerrado queda congelado.',
}

/** Un botón por cambio de estado que la API ofrece (`transiciones_disponibles`), con confirmación. */
export function PlanStatusButtons({ plan }: { plan: Plan }) {
  const update = useUpdatePlan()
  const fullScreen = useMediaQuery('(max-width: 36em)')
  const [option, setOption] = useState<Option | null>(null)
  const [motivo, setMotivo] = useState('')
  const errors = fieldErrors(update.error)

  if (!plan.transiciones_disponibles.length) return null

  function close() {
    setOption(null)
    setMotivo('')
    update.reset()
  }

  function confirm() {
    if (!option) return
    update.mutate(
      { id: plan.id, estado: option.destino, ...(motivo.trim() ? { motivo: motivo.trim() } : {}) },
      { onSuccess: close },
    )
  }

  const reopening = plan.estado === 'cerrado'
  return (
    <>
      <Group gap="xs">
        {plan.transiciones_disponibles.map((t) => (
          <Button
            key={t.destino}
            size="sm"
            variant={t.destino === 'cerrado' ? 'default' : 'filled'}
            onClick={() => setOption(t)}
          >
            {planTransitionLabel(plan.estado, t.destino)}
          </Button>
        ))}
      </Group>
      <Modal
        opened={option !== null}
        onClose={close}
        title={option ? planTransitionLabel(plan.estado, option.destino) : ''}
        fullScreen={fullScreen}
      >
        {option && (
          <Stack gap="sm">
            <Text size="sm">
              El plan <b>{plan.titulo}</b> pasará a «{labelOf(PLAN_STATUS_LABEL, option.destino)}».{' '}
              {reopening ? 'Sus acciones se podrán volver a editar.' : HELP[option.destino]}
            </Text>
            {option.motivo_obligatorio && (
              <Textarea
                label="Motivo"
                description="Queda en el historial del plan"
                required
                autosize
                minRows={2}
                maxLength={1000}
                value={motivo}
                error={errors.motivo}
                onChange={(e) => setMotivo(e.currentTarget.value)}
              />
            )}
            <ErrorAlert error={update.error} title="No se pudo cambiar el estado" />
            <Group justify="flex-end">
              <Button variant="default" onClick={close}>
                Volver
              </Button>
              <Button
                loading={update.isPending}
                disabled={option.motivo_obligatorio && !motivo.trim()}
                onClick={confirm}
              >
                {planTransitionLabel(plan.estado, option.destino)}
              </Button>
            </Group>
          </Stack>
        )}
      </Modal>
    </>
  )
}
