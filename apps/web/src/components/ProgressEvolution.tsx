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

const LEGEND = [
  { label: 'Cumplimiento al cierre de la semana', color: CLOSED },
  { label: 'Semana en curso (valor de hoy)', color: CURRENT },
]
// una sola serie; el color de cada barra va en la fila (`color`), así la semana en curso no suma otra serie apilada
const SERIES = [{ name: 'cumplimiento', label: 'Cumplimiento a la fecha', color: CLOSED }]

type Row = WeekBar & { eje: string; color: string }

const fmt = (v: number | null | undefined) =>
  v === null || v === undefined ? '' : `${v.toLocaleString('es', { maximumFractionDigits: 1 })} %`
// sobre la barra, el % entero (cabe en barras angostas); el decimal va en el tooltip y en la tabla
const fmtShort = (v: number | null | undefined) => (v === null || v === undefined ? '' : `${Math.round(v)} %`)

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

/** % sobre la barra en una sola línea: la etiqueta por defecto de recharts lo parte en barras angostas (celular). */
function BarLabel(props: { x?: number | string; y?: number | string; width?: number | string; value?: unknown }) {
  const x = Number(props.x ?? 0) + Number(props.width ?? 0) / 2
  const y = Number(props.y ?? 0) - 6
  const v = typeof props.value === 'number' ? props.value : null
  if (v === null) return null
  return (
    <text x={x} y={y} textAnchor="middle" fontSize={11} fill="var(--mantine-color-dimmed)">
      {fmtShort(v)}
    </text>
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
    color: b.enCurso ? CURRENT : CLOSED,
  }))
  return (
    <>
      <BarChart
        h={260}
        data={rows}
        dataKey="eje"
        series={SERIES}
        withBarValueLabel
        valueLabelProps={{ content: BarLabel }}
        valueFormatter={(v) => fmtShort(v)}
        gridAxis="y"
        yAxisProps={{ domain: [0, 100], ticks: [0, 25, 50, 75, 100] }}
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
        {LEGEND.map((s) => (
          <Group key={s.label} gap={6} wrap="nowrap">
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
