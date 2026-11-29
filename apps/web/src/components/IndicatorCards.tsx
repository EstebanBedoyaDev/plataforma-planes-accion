import { Card, Group, Progress, SimpleGrid, Stack, Text } from '@mantine/core'
import type { ReactNode } from 'react'

import { useEvidencesEnabled } from '../auth'
import { showReview } from '../completion'
import { formatPct } from '../labels'
import type { Indicators } from '../plans'

export const NO_BASE = 'Sin acciones exigibles todavía'

/** Cumplimiento a la fecha (KPI principal): barra y "X de Y exigibles"; sin base, el texto en lugar de 0 %. */
export function ComplianceSummary({ ind, size = 'lg' }: { ind: Indicators; size?: 'lg' | 'md' }) {
  const value = ind.cumplimiento_a_la_fecha
  if (value === null) {
    return (
      <Text size="sm" c="dimmed">
        {NO_BASE}
      </Text>
    )
  }
  return (
    <Stack gap={4}>
      <Group justify="space-between" align="baseline" wrap="nowrap">
        <Text fw={700} fz={size === 'lg' ? 32 : 24} lh={1}>
          {formatPct(value)}
        </Text>
        <Text size="sm" c="dimmed">
          {ind.exigibles_completadas} de {ind.exigibles} exigibles
        </Text>
      </Group>
      <Progress
        value={value * 100}
        size="lg"
        // Verde con significado (cumplimiento), fijo: no sigue al color de marca. Sin semáforo: el cliente aún no fija
        // umbrales para este indicador
        color="verde.7"
        aria-label={`Cumplimiento a la fecha ${formatPct(value)}`}
      />
    </Stack>
  )
}

function Stat({ label, value, hint, color }: { label: string; value: ReactNode; hint?: string; color?: string }) {
  return (
    <Card withBorder padding="sm">
      <Text size="xs" c="dimmed" fw={500}>
        {label}
      </Text>
      <Text fw={700} fz={22} c={color}>
        {value}
      </Text>
      {hint && (
        <Text size="xs" c="dimmed">
          {hint}
        </Text>
      )}
    </Card>
  )
}

function ratio(value: number | null, empty: string) {
  return value === null ? (
    <Text component="span" size="sm" c="dimmed" fw={400}>
      {empty}
    </Text>
  ) : (
    formatPct(value)
  )
}

/** Tarjetas KPI del plan: cumplimiento a la fecha como principal y los secundarios al lado. */
export function IndicatorCards({ ind, cutoff }: { ind: Indicators; cutoff: string }) {
  const review = showReview(useEvidencesEnabled(), ind.en_revision)
  return (
    <SimpleGrid cols={{ base: 1, sm: 2, lg: 4 }} spacing="sm">
      <Card withBorder padding="sm">
        <Text size="xs" c="dimmed" fw={500} mb={6}>
          Cumplimiento a la fecha · {cutoff}
        </Text>
        <ComplianceSummary ind={ind} />
      </Card>
      <Stat
        label="Avance del plan"
        value={ratio(ind.avance_plan, 'Sin acciones')}
        hint={`${ind.completadas} de ${ind.total} completadas`}
      />
      <Stat
        label="Oportunidad"
        value={ratio(ind.oportunidad, 'Sin completadas todavía')}
        hint={`${ind.completadas_a_tiempo} de ${ind.completadas} a tiempo`}
      />
      <SimpleGrid cols={review ? 3 : 2} spacing="xs">
        <Stat label="Vencidas" value={ind.vencidas} color={ind.vencidas ? 'red.8' : undefined} />
        <Stat label="Por vencer" value={ind.por_vencer} color={ind.por_vencer ? 'orange.8' : undefined} />
        {review && <Stat label="En revisión" value={ind.en_revision} />}
      </SimpleGrid>
    </SimpleGrid>
  )
}
