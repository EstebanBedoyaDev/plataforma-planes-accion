import { Button, Group, NumberInput, Progress, Stack, Text } from '@mantine/core'
import { useState } from 'react'

import { useEvidencesEnabled } from '../auth'
import { progressMax, wantsMarkDone } from '../completion'
import { type Action, useUpdateProgress } from '../plans'
import { CompleteActionModal } from './CompleteActionModal'
import { ErrorAlert } from './ConflictDetails'

export function ProgressBar({ value }: { value: number | null }) {
  if (value === null) return <Text size="sm" c="dimmed">—</Text>
  return (
    <Group gap="xs" wrap="nowrap" miw={110}>
      <Progress value={value} flex={1} color="verde.7" aria-label={`Avance ${value} %`} />
      <Text size="sm">{value} %</Text>
    </Group>
  )
}

/** Avance manual (0 a 99): editable si la API lo permite (`avance_editable`); si no, solo la barra. El 100 % solo
 * se registra al marcar la acción como cumplida: quien puede hacerlo (la API lo ofrece) llega a 100 y se abre ese
 * diálogo.
 * La `key` reinicia el campo cuando llega otro valor de la API (p. ej. lo cambió otra persona). */
export function ProgressControl({ action }: { action: Action }) {
  if (!action.avance_editable) return <ProgressBar value={action.avance} />
  return <ProgressEditor key={`${action.id}:${action.avance}`} action={action} />
}

function ProgressEditor({ action }: { action: Action }) {
  const update = useUpdateProgress()
  const [value, setValue] = useState<number | string>(action.avance ?? 0)
  const [marking, setMarking] = useState(false)
  const max = progressMax(action, useEvidencesEnabled())

  const n = typeof value === 'number' ? value : Number.NaN
  const valid = Number.isInteger(n) && n >= 0 && n <= max
  const markDone = wantsMarkDone(action, n)
  return (
    <Stack gap={4}>
      <Group gap="xs" wrap="nowrap" align="flex-end">
        <NumberInput
          aria-label={`Avance de la acción ${action.seq} (%)`}
          size="xs"
          w={90}
          min={0}
          max={max}
          step={10}
          allowDecimal={false}
          suffix=" %"
          value={value}
          onChange={setValue}
        />
        <Button
          size="xs"
          variant="light"
          disabled={!valid || n === action.avance}
          loading={update.isPending}
          onClick={() => (markDone ? setMarking(true) : update.mutate({ id: action.id, avance: n }))}
        >
          {markDone ? 'Marcar cumplida' : 'Guardar'}
        </Button>
      </Group>
      {max < 100 && (
        <Text size="xs" c="dimmed">
          Hasta 99 %: el 100 % lo registra un aprobador al marcarla cumplida.
        </Text>
      )}
      <ErrorAlert error={update.error} />
      <CompleteActionModal action={action} opened={marking} onClose={() => setMarking(false)} />
    </Stack>
  )
}
