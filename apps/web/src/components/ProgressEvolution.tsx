// «Cumplimiento semana a semana» (fase 11; reglas-negocio §4.2): una barra por semana (lunes a domingo, hora de la
// planta) con el cumplimiento a la fecha al cierre de la semana; la semana en curso usa el valor de hoy. La API sigue
// entregando la serie diaria: aquí se agrupa (`weeklyBars`). Colores con significado explícitos (nunca la marca).
import '@mantine/charts/styles.css'

import { BarChart } from '@mantine/charts'
import { Group, Paper, Skeleton, Table, Text } from '@mantine/core'
import type { UseQueryResult } from '@tanstack/react-query'

import {
  type Evolution,
  evolutionNote,
  formatDelta,
  hasHistory,
  MAX_WEEKS,
  type WeekBar,
  weeklyBars,
  weekTitle,
} from '../evolution'
import { formatDate, formatRatio } from '../labels'
import { ErrorAlert } from './ConflictDetails'
import { ChartCard, DataTable } from './Dashboard'

const CLOSED = '#1e5b45' // verde de "completadas" (como la curva semanal)
const CURRENT = '#7fb39d' // el mismo verde, más claro: la semana en curso todavía puede cambiar

const SERIES = [
  { name: 'cerrada', label: 'Cumplimiento al cierre de la semana', color: CLOSED },
  { name: 'en_curso', label: 'Semana en curso (valor de hoy)', color: CURRENT },
]

type Row = WeekBar & { eje: string; cerrada: number | null; en_curso: number | null }

const fmt = (v: number | null | undefined) =>
  v === null || v === undefined ? '' : `${v.toLocaleString('es', { maximumFractionDigits: 1 })} %`

export function ProgressEvolution({ query }: { query: UseQueryResult<Evolution> }) {
  const note = query.data ? evolutionNote(query.data.filtros_ignorados, query.data.completa) : null
  return (
    <ChartCard
      title="Cumplimiento semana a semana"
      subtitle={
        'Cumplimiento a la fecha (completadas sobre el total sin canceladas) al cierre de cada semana, de lunes a ' +
        'domingo. La semana en curso usa el valor de hoy.' +
        (note ? ` ${note}` : '')
      }
    >
      {query.isPending && <Skeleton h={260} radius="sm" aria-label="Cargando la evolución" />}
      {query.isError && <ErrorAlert error={query.error} />}
      {query.data && <EvolutionBody e={query.data} />}
    </ChartCard>
  )
}

function WeekTooltip({ row }: { row: Row }) {
  const delta = formatDelta(row.delta)
  return (
    <Paper withBorder shadow="md" p="xs" radius="sm">
      <Text size="xs" fw={600}>
        {weekTitle(row)}
      </Text>
      <Text size="sm" fw={700}>
        {row.cumplimiento === null ? '—' : fmt(row.cumplimiento)}
      </Text>
      {delta && (
        <Text size="xs" c="dimmed">
          {delta} vs. semana anterior
        </Text>
      )}
    </Paper>
  )
}

function EvolutionBody({ e }: { e: Evolution }) {
  const today = e.puntos[e.puntos.length - 1]
  const bars = weeklyBars(e.puntos, e.hoy_planta)
  if (!hasHistory(e.puntos))
    return (
      <Text size="sm">
        La evolución empieza hoy: desde la próxima semana se verá semana a semana. Hoy, {formatDate(today.fecha)}:
        cumplimiento <b>{formatRatio(today.cumplimiento)}</b>.
      </Text>
    )
  const rows: Row[] = bars.slice(-MAX_WEEKS).map((b) => ({
    ...b,
    eje: b.enCurso ? 'En curso' : b.etiqueta,
    cerrada: b.enCurso ? null : b.cumplimiento,
    en_curso: b.enCurso ? b.cumplimiento : null,
  }))
  return (
    <>
      <BarChart
        h={260}
        data={rows}
        dataKey="eje"
        type="stacked"
        series={SERIES}
        withBarValueLabel
        valueFormatter={(v) => fmt(v)}
        gridAxis="y"
        yAxisProps={{ domain: [0, 100] }}
        unit=" %"
        maxBarWidth={48}
        tooltipAnimationDuration={0}
        tooltipProps={{
          content: ({ payload }) => {
            const row = payload?.[0]?.payload as Row | undefined
            return row ? <WeekTooltip row={row} /> : null
          },
        }}
        aria-label="Cumplimiento a la fecha al cierre de cada semana"
      />
      <Group gap="md" justify="center">
        {SERIES.map((s) => (
          <Group key={s.name} gap={6} wrap="nowrap">
            <span aria-hidden style={{ width: 12, height: 12, borderRadius: 2, background: s.color }} />
            <Text size="xs">{s.label}</Text>
          </Group>
        ))}
      </Group>
      {bars.length === 1 && (
        <Text size="xs" c="dimmed">
          Por ahora solo hay datos de esta semana: desde la próxima se verá semana a semana.
        </Text>
      )}
      {bars.length > MAX_WEEKS && (
        <Text size="xs" c="dimmed">
          Se ven las últimas {MAX_WEEKS} semanas; la tabla las lista todas.
        </Text>
      )}
      <DataTable label="Ver como tabla">
        <Table.ScrollContainer minWidth={420} mah={320}>
          <Table striped fz="sm" verticalSpacing={4}>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Semana</Table.Th>
                <Table.Th ta="right">Cumplimiento</Table.Th>
                <Table.Th ta="right">Frente a la anterior</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {[...bars].reverse().map((b) => (
                <Table.Tr key={b.lunes}>
                  <Table.Td>{weekTitle(b)}</Table.Td>
                  <Table.Td ta="right">{b.cumplimiento === null ? '—' : fmt(b.cumplimiento)}</Table.Td>
                  <Table.Td ta="right">{formatDelta(b.delta) ?? '—'}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      </DataTable>
    </>
  )
}
