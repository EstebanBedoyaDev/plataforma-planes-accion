import { Card, Progress, SimpleGrid, Stack, Text } from '@mantine/core'
import type { ReactNode } from 'react'

import { useEvidencesEnabled } from '../auth'
import { showReview } from '../completion'
import { formatPct, formatRatio } from '../labels'
import type { Indicators } from '../plans'

/** Cumplimiento a la fecha (KPI principal: completadas / total sin canceladas, 2026-11-29) con su barra; «—» sin
 * acciones. Sin texto de apoyo (pedido del cliente). */
function ComplianceSummary({ ind }: { ind: Indicators }) {
  const value = ind.cumplimiento_a_la_fecha
  return (
    <Stack gap={4}>
      <Text fw={700} fz={32} lh={1}>
        {formatRatio(value)}
      </Text>
      <Progress
        value={(value ?? 0) * 100}
        size="lg"
        // Verde con significado (cumplimiento), fijo: no sigue al color de marca. Sin semáforo: el cliente aún no fija
        // umbrales para este indicador
        color="verde.7"
        aria-label={`Cumplimiento a la fecha ${value === null ? 'sin acciones' : formatPct(value)}`}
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

/** Tarjetas KPI del plan: N.º de actividades, cumplimiento a la fecha (principal) y los secundarios al lado. */
export function IndicatorCards({ ind, cutoff }: { ind: Indicators; cutoff: string }) {
  const review = showReview(useEvidencesEnabled(), ind.en_revision)
  return (
    <SimpleGrid cols={{ base: 2, lg: 4 }} spacing="sm">
      <Stat label="N.º de actividades" value={ind.total} />
      <Card withBorder padding="sm">
        <Text size="xs" c="dimmed" fw={500} mb={6}>
          Cumplimiento a la fecha · {cutoff}
        </Text>
        <ComplianceSummary ind={ind} />
      </Card>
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
