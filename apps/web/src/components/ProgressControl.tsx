import { Button, Group, NumberInput, Progress, Stack, Text } from '@mantine/core'
import { useState } from 'react'

import { type Action, useUpdateProgress } from '../plans'
import { ErrorAlert } from './ConflictDetails'

export function ProgressBar({ value }: { value: number | null }) {
  if (value === null) return <Text size="sm" c="dimmed">—</Text>
  return (
    <Group gap="xs" wrap="nowrap" miw={110}>
      <Progress value={value} flex={1} aria-label={`Avance ${value} %`} />
      <Text size="sm">{value} %</Text>
    </Group>
  )
}

/** Avance manual (0 a 100): editable si la API lo permite (`avance_editable`); si no, solo la barra. */
export function ProgressControl({ action }: { action: Action }) {
  const update = useUpdateProgress()
  const [value, setValue] = useState<number | string>(action.avance ?? 0)

  if (!action.avance_editable) return <ProgressBar value={action.avance} />

  const n = typeof value === 'number' ? value : Number.NaN
  const valid = Number.isInteger(n) && n >= 0 && n <= 100
  return (
    <Stack gap={4}>
      <Group gap="xs" wrap="nowrap" align="flex-end">
        <NumberInput
          aria-label={`Avance de la acción ${action.seq} (%)`}
          size="xs"
          w={90}
          min={0}
          max={100}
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
          onClick={() => update.mutate({ id: action.id, avance: n })}
        >
          Guardar
        </Button>
      </Group>
      <ErrorAlert error={update.error} />
    </Stack>
  )
}
