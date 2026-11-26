// Tablero visual (fase 8, reglas-negocio §4.1). Solo muestra lo que calcula la API. Accesible: el color nunca es la
// única señal (cada gráfico tiene valores y etiquetas visibles y una tabla equivalente) y todo filtro que se puede
// aplicar con un clic en un gráfico también se aplica con un botón de su tabla o leyenda.
import '@mantine/charts/styles.css'

import { BarChart, DonutChart, LineChart } from '@mantine/charts'
import {
  Accordion,
  Badge,
  Button,
  Card,
  CloseButton,
  Grid,
  Group,
  Progress,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Table,
  Text,
  Title,
  UnstyledButton,
} from '@mantine/core'
import { type ReactNode, useState } from 'react'

import {
  type BarRow,
  conditionSlices,
  type Countdown,
  countdownText,
  type DashboardFilters,
  dayOfPlanText,
  type DashboardSummary,
  FILTER_KEYS,
  FILTER_LABEL,
  type FilterKey,
  type FilterOptions,
  filterValueLabel,
  type Group as GroupData,
  groupBars,
  weeklyPoints,
} from '../dashboard'
import { CONDITION_LABEL, CONDITION_URGENCY, formatDate, formatPct, labelOf, PRIORITY_LABEL } from '../labels'
import { NO_BASE } from './IndicatorCards'

const DONE = '#1e5b45' // verde principal: completadas
const PENDING = '#adb5bd' // neutro: lo que falta (con etiqueta y tabla, nunca solo el color)
const PLANNED = '#1c7ed6'

const PRIORITY_OPTIONS = Object.entries(PRIORITY_LABEL).map(([value, label]) => ({ value, label }))
const CONDITION_OPTIONS = Object.keys(CONDITION_URGENCY)
  .sort((a, b) => CONDITION_URGENCY[a] - CONDITION_URGENCY[b])
  .map((c) => ({ value: c, label: CONDITION_LABEL[c] }))

// ---------- filtros ----------

function FilterBar({
  filters,
  options,
  onChange,
}: {
  filters: DashboardFilters
  options: FilterOptions
  onChange: (f: DashboardFilters) => void
}) {
  const set = (k: FilterKey, v: string | null) => onChange({ ...filters, [k]: v ?? undefined })
  const selects: { key: FilterKey; data: { value: string; label: string }[] }[] = [
    { key: 'distrito', data: options.distritos.map((v) => ({ value: v, label: v })) },
    { key: 'finca', data: options.fincas.map((v) => ({ value: v, label: v })) },
    { key: 'categoria', data: options.categorias.map((v) => ({ value: v, label: v })) },
    { key: 'prioridad', data: PRIORITY_OPTIONS },
    { key: 'condicion', data: CONDITION_OPTIONS },
  ]
  const active = FILTER_KEYS.filter((k) => filters[k])
  return (
    <Stack gap="xs">
      <SimpleGrid cols={{ base: 2, sm: 3, md: 5 }} spacing="xs">
        {selects
          .filter((s) => s.data.length > 0 || filters[s.key])
          .map((s) => (
            <Select
              key={s.key}
              size="xs"
              label={FILTER_LABEL[s.key]}
              placeholder="Todos"
              clearable
              searchable
              data={s.data}
              value={filters[s.key] ?? null}
              onChange={(v) => set(s.key, v)}
            />
          ))}
      </SimpleGrid>
      {active.length > 0 && (
        <Group gap="xs" aria-live="polite">
          <Text size="xs" c="dimmed">
            Filtrado por:
          </Text>
          {active.map((k) => (
            <Badge
              key={k}
              variant="light"
              tt="none"
              rightSection={
                <CloseButton size="xs" aria-label={`Quitar filtro ${FILTER_LABEL[k]}`} onClick={() => set(k, null)} />
              }
            >
              {FILTER_LABEL[k]}: {filterValueLabel(k, filters[k] ?? '')}
            </Badge>
          ))}
          <Button size="compact-xs" variant="subtle" onClick={() => onChange({})}>
            Quitar todos
          </Button>
        </Group>
      )}
    </Stack>
  )
}

// ---------- tarjetas ----------

function Kpi({ label, value, hint, tone }: { label: string; value: ReactNode; hint?: string; tone?: string }) {
  return (
    <Card withBorder padding="sm" radius="md">
      <Text size="xs" c="dimmed" fw={500} tt="uppercase" lts={0.3}>
        {label}
      </Text>
      <Text fw={700} fz={28} lh={1.2} c={tone}>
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

function CountdownCard({ c, label }: { c: Countdown | null; label: string }) {
  if (!c) {
    return (
      <Card withBorder padding="md" radius="md">
        <Text size="xs" c="dimmed" fw={500} tt="uppercase">
          {label}
        </Text>
        <Text size="sm" c="dimmed" mt={4}>
          Sin fecha de finalización ni acciones abiertas.
        </Text>
      </Card>
    )
  }
  const color = c.urgente ? 'red.8' : 'verde.7'
  return (
    <Card
      withBorder
      padding="md"
      radius="md"
      style={{ borderColor: `var(--mantine-color-${c.urgente ? 'red-6' : 'verde-3'})`, borderWidth: 2 }}
    >
      <Text size="xs" c="dimmed" fw={500} tt="uppercase">
        {label}
      </Text>
      <Group gap="xs" align="baseline" wrap="nowrap">
        <Text fw={800} fz={48} lh={1} c={color}>
          {Math.abs(c.dias)}
        </Text>
        <Text fw={600} c={color}>
          {c.dias < 0 ? (Math.abs(c.dias) === 1 ? 'día de atraso' : 'días de atraso') : c.dias === 1 ? 'día' : 'días'}
        </Text>
      </Group>
      <Text size="sm" mt={4}>
        {countdownText(c)} · {formatDate(c.fecha)}
      </Text>
      {dayOfPlanText(c) && c.transcurrido !== null && (
        <Stack gap={2} mt="xs">
          <Group justify="space-between" wrap="nowrap">
            <Text size="xs" fw={600}>
              {dayOfPlanText(c)}
            </Text>
            <Text size="xs" c="dimmed">
              {formatPct(c.transcurrido)} del tiempo
            </Text>
          </Group>
          <Progress
            value={c.transcurrido * 100}
            size="sm"
            color={c.urgente ? 'red.7' : 'verde.7'}
            aria-label={`Tiempo transcurrido del plan: ${dayOfPlanText(c)} (${formatPct(c.transcurrido)})`}
          />
          {c.inicio && (
            <Text size="xs" c="dimmed">
              Desde el {formatDate(c.inicio)}
            </Text>
          )}
        </Stack>
      )}
      {c.urgente && (
        <Text size="xs" c="red.8" fw={600}>
          {c.dias < 0 ? 'La fecha de finalización ya pasó' : 'Quedan pocos días'}
        </Text>
      )}
    </Card>
  )
}

function Kpis({ s }: { s: DashboardSummary }) {
  const ind = s.indicadores
  const n = (k: string) => s.por_estado[k] ?? 0
  return (
    <SimpleGrid cols={{ base: 2, xs: 4 }} spacing="xs">
      <Kpi label="Total" value={ind.total} hint="Sin canceladas" />
      <Kpi label="Completadas" value={n('completada')} />
      <Kpi label="En revisión" value={n('en_revision')} />
      <Kpi label="En progreso" value={n('en_progreso')} />
      <Kpi label="Sin empezar" value={n('pendiente')} />
      <Kpi label="Vencidas" value={ind.vencidas} tone={ind.vencidas ? 'red.8' : undefined} />
      <Kpi
        label="Cumplimiento a la fecha"
        value={ind.cumplimiento_a_la_fecha === null ? '—' : formatPct(ind.cumplimiento_a_la_fecha)}
        hint={
          ind.cumplimiento_a_la_fecha === null ? NO_BASE : `${ind.exigibles_completadas} de ${ind.exigibles} exigibles`
        }
      />
      <Kpi
        label="Avance"
        value={ind.avance_plan === null ? '—' : formatPct(ind.avance_plan)}
        hint={`${ind.completadas} de ${ind.total} completadas`}
      />
    </SimpleGrid>
  )
}

// ---------- gráficos ----------

function ChartCard({ title, subtitle, children }: { title: string; subtitle?: string; children: ReactNode }) {
  return (
    <Card withBorder padding="md" radius="md">
      <Stack gap="sm">
        <div>
          <Title order={3} size="h5">
            {title}
          </Title>
          {subtitle && (
            <Text size="xs" c="dimmed">
              {subtitle}
            </Text>
          )}
        </div>
        {children}
      </Stack>
    </Card>
  )
}

function DataTable({ label, children }: { label: string; children: ReactNode }) {
  return (
    <Accordion variant="contained" chevronPosition="left">
      <Accordion.Item value="tabla">
        <Accordion.Control>
          <Text size="xs">{label}</Text>
        </Accordion.Control>
        <Accordion.Panel>{children}</Accordion.Panel>
      </Accordion.Item>
    </Accordion>
  )
}

function ConditionDonut({ s, onPick }: { s: DashboardSummary; onPick: (condicion: string) => void }) {
  const slices = conditionSlices(s.por_condicion)
  const total = slices.reduce((acc, x) => acc + x.value, 0)
  if (!total) return <Text c="dimmed">Sin acciones.</Text>
  return (
    <Group align="center" gap="lg" wrap="wrap" justify="center">
      <DonutChart
        data={slices}
        size={170}
        thickness={26}
        paddingAngle={2}
        strokeWidth={2}
        chartLabel={`${total} acciones`}
        tooltipDataSource="segment"
        aria-label="Acciones por condición"
        cellProps={(cell) => ({
          style: { cursor: 'pointer' },
          onClick: () => {
            const hit = slices.find((x) => x.name === cell.name)
            if (hit) onPick(hit.condicion)
          },
        })}
      />
      {/* Leyenda con número y % visibles: también es la tabla equivalente y el filtro por teclado */}
      <Stack gap={4} miw={180} role="list" aria-label="Condiciones">
        {slices.map((x) => (
          <UnstyledButton key={x.condicion} role="listitem" onClick={() => onPick(x.condicion)}>
            <Group gap="xs" wrap="nowrap">
              <span
                aria-hidden
                style={{ width: 12, height: 12, borderRadius: 3, background: x.cssVar, display: 'inline-block' }}
              />
              <Text size="sm" style={{ flex: 1 }}>
                {x.name}
              </Text>
              <Text size="sm" fw={600}>
                {x.value}
              </Text>
              <Text size="xs" c="dimmed" w={40} ta="right">
                {Math.round((x.value / total) * 100)} %
              </Text>
            </Group>
          </UnstyledButton>
        ))}
      </Stack>
    </Group>
  )
}

function PriorityProgress({ groups, onPick }: { groups: GroupData[]; onPick: (v: string) => void }) {
  if (!groups.length) return <Text c="dimmed">Sin acciones.</Text>
  return (
    <Stack gap="sm">
      {groups.map((g) => (
        <UnstyledButton key={g.valor ?? ''} onClick={() => g.valor && onPick(g.valor)}>
          <Group justify="space-between" mb={4} wrap="nowrap">
            <Text size="sm" fw={600}>
              {labelOf(PRIORITY_LABEL, g.valor ?? '')}
            </Text>
            <Text size="sm">
              {g.completadas} de {g.total} · <b>{g.avance === null ? '—' : formatPct(g.avance)}</b>
            </Text>
          </Group>
          <Progress
            value={(g.avance ?? 0) * 100}
            size="lg"
            color="verde.7"
            aria-label={`Prioridad ${labelOf(PRIORITY_LABEL, g.valor ?? '')}: ${g.avance === null ? 'sin base' : formatPct(g.avance)} de avance`}
          />
        </UnstyledButton>
      ))}
    </Stack>
  )
}

function GroupTable({ rows, onPick }: { rows: BarRow[]; onPick: (v: string | null) => void }) {
  return (
    <Table striped fz="sm" verticalSpacing={4}>
      <Table.Thead>
        <Table.Tr>
          <Table.Th>Grupo</Table.Th>
          <Table.Th ta="right">Total</Table.Th>
          <Table.Th ta="right">Completadas</Table.Th>
          <Table.Th ta="right">Avance</Table.Th>
          <Table.Th />
        </Table.Tr>
      </Table.Thead>
      <Table.Tbody>
        {rows.map((r) => (
          <Table.Tr key={r.nombre}>
            <Table.Td>{r.nombre}</Table.Td>
            <Table.Td ta="right">{r.Completadas + r.Pendientes}</Table.Td>
            <Table.Td ta="right">{r.Completadas}</Table.Td>
            <Table.Td ta="right">{r.avance === null ? '—' : formatPct(r.avance)}</Table.Td>
            <Table.Td ta="right">
              {r.valor !== null && (
                <Button size="compact-xs" variant="subtle" onClick={() => onPick(r.valor)}>
                  Ver acciones
                </Button>
              )}
            </Table.Td>
          </Table.Tr>
        ))}
      </Table.Tbody>
    </Table>
  )
}

function GroupBars({ groups, onPick }: { groups: GroupData[]; onPick: (v: string | null) => void }) {
  const { rows, hidden } = groupBars(groups)
  if (!rows.length) return <Text c="dimmed">Sin datos para este desglose.</Text>
  return (
    <Stack gap="xs">
      <BarChart
        h={rows.length * 34 + 60}
        data={rows}
        dataKey="nombre"
        orientation="vertical"
        type="stacked"
        series={[
          { name: 'Completadas', color: DONE },
          { name: 'Pendientes', label: 'Sin completar', color: PENDING },
        ]}
        withLegend
        legendProps={{ verticalAlign: 'bottom', height: 30 }}
        gridAxis="x"
        yAxisProps={{ width: 110, interval: 0 }}
        maxBarWidth={22}
        withBarValueLabel
        valueLabelProps={{ position: 'inside', fill: 'white', fontSize: 11 }}
        aria-label="Acciones por grupo: completadas y sin completar"
        barProps={{
          style: { cursor: 'pointer' },
          onClick: (bar: unknown) => {
            const payload = (bar as { payload?: BarRow }).payload
            if (payload) onPick(payload.valor)
          },
        }}
      />
      {hidden > 0 && (
        <Text size="xs" c="dimmed">
          Y {hidden} grupo(s) más con menos acciones: úsalos desde los filtros.
        </Text>
      )}
      <DataTable label="Ver como tabla">
        <GroupTable rows={rows} onPick={onPick} />
      </DataTable>
    </Stack>
  )
}

function WeeklyCurve({ s }: { s: DashboardSummary }) {
  const points = weeklyPoints(s.serie_semanal)
  if (!points.length) return <Text c="dimmed">Sin semanas para mostrar.</Text>
  const last = [...points].reverse().find((p) => p.Cumplidas !== null)
  return (
    <Stack gap="xs">
      <LineChart
        h={240}
        data={points}
        dataKey="etiqueta"
        series={[
          { name: 'Planeadas', color: PLANNED, strokeDasharray: '6 4' },
          { name: 'Cumplidas', color: DONE },
        ]}
        withLegend
        legendProps={{ verticalAlign: 'bottom', height: 30 }}
        curveType="linear"
        strokeWidth={2}
        connectNulls={false}
        gridAxis="y"
        tooltipAnimationDuration={0}
        aria-label="Curva semanal de acciones cumplidas frente a planeadas"
      />
      {last && (
        <Text size="sm">
          Semana del {formatDate(last.semana)}: <b>{last.Cumplidas}</b> cumplidas de <b>{last.Planeadas}</b> planeadas
          (acumulado).
        </Text>
      )}
      <DataTable label="Ver como tabla">
        <Table striped fz="sm" verticalSpacing={4}>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Semana (lunes)</Table.Th>
              <Table.Th ta="right">Planeadas</Table.Th>
              <Table.Th ta="right">Cumplidas</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {points.map((p) => (
              <Table.Tr key={p.semana}>
                <Table.Td>{formatDate(p.semana)}</Table.Td>
                <Table.Td ta="right">{p.Planeadas}</Table.Td>
                <Table.Td ta="right">{p.Cumplidas ?? '—'}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </DataTable>
    </Stack>
  )
}

// ---------- tablero ----------

export function DashboardView({
  resumen,
  conteo,
  conteoLabel,
  opciones,
  filters,
  onFilters,
  hoy,
  children,
}: {
  resumen: DashboardSummary
  conteo: Countdown | null
  conteoLabel: string
  opciones: FilterOptions
  filters: DashboardFilters
  onFilters: (f: DashboardFilters) => void
  hoy: string
  /** Lista de acciones del grupo elegido (la pone quien usa el tablero). */
  children?: ReactNode
}) {
  const [place, setPlace] = useState<'distrito' | 'finca'>('distrito')
  const pick = (k: FilterKey) => (v: string | null) => {
    if (v) onFilters({ ...filters, [k]: v })
  }
  return (
    <Stack gap="md">
      <FilterBar filters={filters} options={opciones} onChange={onFilters} />
      <Grid gap="xs">
        <Grid.Col span={{ base: 12, md: 3 }}>
          <CountdownCard c={conteo} label={conteoLabel} />
        </Grid.Col>
        <Grid.Col span={{ base: 12, md: 9 }}>
          <Kpis s={resumen} />
        </Grid.Col>
      </Grid>
      <Text size="xs" c="dimmed">
        Calculado al {formatDate(hoy)} (hoy en la planta). Clic en un gráfico o en su tabla para ver esas acciones.
      </Text>
      <SimpleGrid cols={{ base: 1, md: 2 }} spacing="md">
        <ChartCard title="Acciones por condición">
          <ConditionDonut s={resumen} onPick={pick('condicion')} />
        </ChartCard>
        <ChartCard title="Avance por prioridad" subtitle="Completadas sobre el total de cada prioridad (sin canceladas)">
          <PriorityProgress groups={resumen.por_prioridad} onPick={(v) => pick('prioridad')(v)} />
        </ChartCard>
        <ChartCard title="Por categoría" subtitle="Completadas y sin completar">
          <GroupBars groups={resumen.por_categoria} onPick={pick('categoria')} />
        </ChartCard>
        <ChartCard title={place === 'distrito' ? 'Por distrito' : 'Por finca'} subtitle="Completadas y sin completar">
          <SegmentedControl
            size="xs"
            aria-label="Agrupar por"
            data={[
              { value: 'distrito', label: 'Distrito' },
              { value: 'finca', label: 'Finca' },
            ]}
            value={place}
            onChange={(v) => setPlace(v === 'finca' ? 'finca' : 'distrito')}
          />
          <GroupBars
            groups={place === 'distrito' ? resumen.por_distrito : resumen.por_finca}
            onPick={pick(place)}
          />
        </ChartCard>
      </SimpleGrid>
      <ChartCard
        title="Cumplidas frente a planeadas, por semana"
        subtitle="Acumulado. Planeadas según la fecha límite original; las semanas futuras no tienen cumplidas."
      >
        <WeeklyCurve s={resumen} />
      </ChartCard>
      {children}
    </Stack>
  )
}
