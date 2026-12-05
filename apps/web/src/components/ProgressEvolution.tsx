// «Evolución del cumplimiento» (decisión del cliente, 2026-12-05; reglas-negocio §4.2): una línea por día con el
// cumplimiento a la fecha, el avance promedio reportado y el esperado por fechas. Hoy se calcula en vivo; los días
// anteriores salen de las fotos diarias. Colores con significado explícitos (nunca la marca).
import '@mantine/charts/styles.css'

import { ChartTooltip, LineChart } from '@mantine/charts'
import { Loader, Table, Text } from '@mantine/core'
import type { UseQueryResult } from '@tanstack/react-query'

import {
  type Evolution,
  evolutionNote,
  type EvolutionRow,
  evolutionRows,
  evolutionTooltipTitle,
  hasHistory,
  SERIES,
} from '../evolution'
import { formatDate, formatRatio } from '../labels'
import { ErrorAlert } from './ConflictDetails'
import { ChartCard, DataTable } from './Dashboard'

const COMPLIANCE = '#1e5b45' // verde de "completadas" (como la curva semanal)
const REPORTED = '#e8590c' // naranja: avance que reportan los responsables
const EXPECTED = '#1c7ed6' // azul claro discontinuo: lo que el cronograma esperaba (como "Planeadas")

const SERIES_DEF = [
  { name: SERIES.cumplimiento, color: COMPLIANCE },
  { name: SERIES.avance, color: REPORTED },
  { name: SERIES.esperado, color: EXPECTED, strokeDasharray: '6 4' },
]

const fmt = (v: number) => `${v.toLocaleString('es', { maximumFractionDigits: 1 })} %`

export function ProgressEvolution({ query }: { query: UseQueryResult<Evolution> }) {
  const note = query.data ? evolutionNote(query.data.filtros_ignorados, query.data.completa) : null
  return (
    <ChartCard
      title="Evolución del cumplimiento"
      subtitle={
        'Por día: cumplimiento a la fecha, avance promedio reportado (completadas = 100 %) y avance esperado según ' +
        'las fechas. Hoy, en vivo.' +
        (note ? ` ${note}` : '')
      }
    >
      {query.isPending && <Loader size="sm" aria-label="Cargando la evolución" />}
      {query.isError && <ErrorAlert error={query.error} />}
      {query.data && <EvolutionBody e={query.data} />}
    </ChartCard>
  )
}

function EvolutionBody({ e }: { e: Evolution }) {
  const rows = evolutionRows(e.puntos)
  const today = e.puntos[e.puntos.length - 1]
  if (!hasHistory(e.puntos))
    return (
      <Text size="sm">
        La evolución empieza hoy: desde mañana se verá día a día. Hoy, {formatDate(today.fecha)}: cumplimiento{' '}
        <b>{formatRatio(today.cumplimiento)}</b>, avance reportado <b>{formatRatio(today.avance_reportado)}</b>,
        esperado <b>{formatRatio(today.esperado)}</b>.
      </Text>
    )
  return (
    <>
      <LineChart
        h={260}
        data={rows}
        dataKey="etiqueta"
        series={SERIES_DEF}
        withLegend
        legendProps={{ verticalAlign: 'bottom', height: 30 }}
        curveType="linear"
        strokeWidth={2}
        withDots={rows.length <= 31}
        connectNulls={false}
        gridAxis="y"
        yAxisProps={{ domain: [0, 100] }}
        unit=" %"
        valueFormatter={fmt}
        tooltipAnimationDuration={0}
        tooltipProps={{
          content: ({ payload }) => {
            const row = payload?.[0]?.payload as EvolutionRow | undefined
            if (!row) return null
            return (
              <ChartTooltip
                label={evolutionTooltipTitle(row.fecha, row.dia_plan)}
                payload={payload}
                series={SERIES_DEF}
                valueFormatter={fmt}
              />
            )
          },
        }}
        aria-label="Evolución diaria del cumplimiento, del avance reportado y del avance esperado"
      />
      <DataTable label="Ver como tabla">
        <Table.ScrollContainer minWidth={520} mah={320}>
          <Table striped fz="sm" verticalSpacing={4}>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Fecha</Table.Th>
                <Table.Th ta="right">Día del plan</Table.Th>
                <Table.Th ta="right">Cumplimiento</Table.Th>
                <Table.Th ta="right">Avance reportado</Table.Th>
                <Table.Th ta="right">Esperado</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {[...e.puntos].reverse().map((p) => (
                <Table.Tr key={p.fecha}>
                  <Table.Td>{formatDate(p.fecha)}</Table.Td>
                  <Table.Td ta="right">{p.dia_plan ?? '—'}</Table.Td>
                  <Table.Td ta="right">{formatRatio(p.cumplimiento)}</Table.Td>
                  <Table.Td ta="right">{formatRatio(p.avance_reportado)}</Table.Td>
                  <Table.Td ta="right">{formatRatio(p.esperado)}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      </DataTable>
    </>
  )
}
