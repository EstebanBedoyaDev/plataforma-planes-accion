// Tablero visual (fase 8 y 8b, reglas-negocio §4.1). Solo muestra lo que calcula la API. Accesible: el color nunca
// es la única señal (cada tarjeta y barra tiene etiqueta, número y % visibles; las barras apiladas, una tabla
// equivalente) y todo filtro que se aplica con un clic también se aplica con un botón o con la barra de filtros.
import '@mantine/charts/styles.css'

import { BarChart, LineChart } from '@mantine/charts'
import {
  Accordion,
  Anchor,
  Badge,
  Button,
  Card,
  CloseButton,
  Grid,
  Group,
  MultiSelect,
  Progress,
  Select,
  SimpleGrid,
  Stack,
  Table,
  Text,
  Title,
  UnstyledButton,
} from '@mantine/core'
import { useElementSize } from '@mantine/hooks'
import type { ReactNode } from 'react'

import {
  areaOptions,
  type BarRow,
  conditionCards,
  type Countdown,
  type DashboardFilters,
  type DashboardKind,
  type DashboardScope,
  type DashboardSummary,
  FILTER_KEYS,
  FILTER_LABEL,
  type FilterKey,
  filterSelects,
  type FilterOptions,
  filterValueLabel,
  type Group as GroupData,
  groupBars,
  hasFilters,
  pctLabelPlacement,
  type ProgressRow,
  progressRows,
  departmentGauges,
  type ScopeOption,
  showAreaFilter,
  statusCards,
  weeklyPoints,
} from '../dashboard'
import { formatDate, formatPct, formatRatio, labelOf, PRIORITY_LABEL } from '../labels'
import { CountdownCard } from './CountdownCard'
import { DepartmentGauges } from './GaugeChart'
import { KpiCard } from './KpiCard'

const DONE = '#1e5b45' // verde con significado: completadas (no es el color de marca)
const PENDING = '#adb5bd' // neutro: lo que falta (con etiqueta y tabla, nunca solo el color)
const PLANNED = '#1c7ed6'

const PRIORITY_OPTIONS = Object.entries(PRIORITY_LABEL).map(([value, label]) => ({ value, label }))

// ---------- filtros ----------

/** Filtros de cada tablero (`filterSelects`). Estado y condición no tienen lista: los ponen las tarjetas y se ven
 * (y se quitan) en «Filtrado por», como cualquier otro. */
function FilterBar({
  filters,
  options,
  scopeOptions,
  keys,
  onChange,
}: {
  keys: FilterKey[]
  filters: DashboardFilters
  options: FilterOptions
  scopeOptions?: ScopeOption[]
  onChange: (f: DashboardFilters) => void
}) {
  const set = (k: FilterKey, v: string | null) => onChange({ ...filters, [k]: v ?? undefined })
  const values = (xs: string[]) => xs.map((v) => ({ value: v, label: v }))
  const data: Partial<Record<FilterKey, { value: string; label: string }[]>> = {
    area: values(options.areas),
    distrito: values(options.distritos),
    finca: values(options.fincas),
    categoria: values(options.categorias),
    prioridad: PRIORITY_OPTIONS,
  }
  const selects = keys.map((key) => ({ key, data: data[key] ?? [] }))
  const areaData = scopeOptions ? areaOptions(scopeOptions) : []
  const areaLabel = new Map(areaData.map((o) => [o.value, o.label]))
  const areas = filters.areas ?? []
  const active = FILTER_KEYS.filter((k) => filters[k])
  return (
    <Stack gap="xs">
      {scopeOptions && showAreaFilter(scopeOptions) && (
        <MultiSelect
          label="Área"
          description="Departamentos y, dentro de cada uno, sus áreas. Sin selección: todo lo que puedes ver."
          placeholder={areas.length ? undefined : 'Todo lo que puedes ver'}
          data={areaData}
          value={areas}
          onChange={(v) => onChange({ ...filters, areas: v.length ? v : undefined })}
          searchable
          clearable
          hidePickedOptions
          maw={640}
        />
      )}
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
      {hasFilters(filters) && (
        <Group gap="xs" aria-live="polite">
          <Text size="xs" c="dimmed">
            Filtrado por:
          </Text>
          {areas.map((token) => (
            <Badge
              key={`area-${token}`}
              variant="light"
              tt="none"
              rightSection={
                <CloseButton
                  size="xs"
                  aria-label={`Quitar área ${areaLabel.get(token) ?? token}`}
                  onClick={() => {
                    const rest = areas.filter((t) => t !== token)
                    onChange({ ...filters, areas: rest.length ? rest : undefined })
                  }}
                />
              }
            >
              Área: {areaLabel.get(token) ?? token}
            </Badge>
          ))}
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

/** N.º de actividades (sin canceladas) y, después, cumplimiento a la fecha = completadas / total (2026-11-29). */
function Kpis({ s }: { s: DashboardSummary }) {
  const ind = s.indicadores
  return (
    // Escritorio: una columna que se estira a la altura de la cuenta regresiva (sin huecos, fase 11); celular: dos
    // tarjetas lado a lado bajo la cuenta regresiva.
    <SimpleGrid
      cols={{ base: 2, md: 1 }}
      spacing="xs"
      h="100%"
      style={{ gridAutoRows: '1fr' }}
      component="section"
      aria-label="Indicadores principales"
    >
      <KpiCard label="N.º de actividades" value={ind.total} />
      <KpiCard
        label="Cumplimiento a la fecha"
        value={formatRatio(ind.cumplimiento_a_la_fecha)}
        progress={ind.cumplimiento_a_la_fecha}
      />
    </SimpleGrid>
  )
}

/** Tarjeta grande que filtra al hacer clic (otra vez, quita el filtro). El color acompaña: nunca va solo. */
function PickCard({
  label,
  value,
  hint,
  color,
  active,
  onClick,
}: {
  label: string
  value: number
  hint?: string
  color?: string
  active: boolean
  onClick: () => void
}) {
  const accent = color ? `var(--mantine-color-${color.replace('.', '-')})` : 'var(--mantine-color-gray-4)'
  return (
    <UnstyledButton
      onClick={onClick}
      disabled={!value && !active}
      aria-pressed={active}
      aria-label={`${label}: ${value}${hint ? ` (${hint})` : ''}. ${active ? 'Quitar filtro' : 'Ver esas acciones'}`}
      style={{ opacity: !value && !active ? 0.6 : 1, cursor: !value && !active ? 'default' : 'pointer' }}
    >
      <Card
        withBorder
        padding="sm"
        radius="md"
        h="100%"
        style={{
          borderLeft: `6px solid ${accent}`,
          outline: active ? `2px solid ${accent}` : undefined,
          background: active ? 'var(--mantine-color-gray-0)' : undefined,
        }}
      >
        <Text size="xs" fw={600} tt="uppercase" lts={0.3}>
          {label}
        </Text>
        <Text fw={800} fz={32} lh={1.15}>
          {value}
        </Text>
        <Text size="xs" c="dimmed">
          {hint ?? '\u00a0'}
        </Text>
      </Card>
    </UnstyledButton>
  )
}

function CardRow({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Stack gap={6} component="section" aria-label={title}>
      <Title order={3} size="h6" c="dimmed" tt="uppercase" lts={0.3}>
        {title}
      </Title>
      {children}
    </Stack>
  )
}

/** Sin empezar, En proceso y Completadas: suman el N.º de actividades de arriba (sin tarjeta «Total» repetida). */
function StatusCards({ s, filters, onFilters }: CardProps) {
  const cards = statusCards(s)
  return (
    <SimpleGrid cols={{ base: 2, sm: 3 }} spacing="xs">
      {cards.map((c) => (
        <PickCard
          key={c.estado}
          label={c.label}
          value={c.value}
          hint={c.pct === null ? undefined : `${formatPct(c.pct)} del total`}
          active={filters.estado === c.estado}
          onClick={() =>
            onFilters({ ...filters, estado: filters.estado === c.estado ? undefined : c.estado, condicion: undefined })
          }
        />
      ))}
    </SimpleGrid>
  )
}

function ConditionCards({ s, filters, onFilters }: CardProps) {
  const cards = conditionCards(s.por_condicion)
  const isActive = (f: DashboardFilters) =>
    (f.estado ?? undefined) === filters.estado && (f.condicion ?? undefined) === filters.condicion
  return (
    <SimpleGrid cols={{ base: 2, sm: cards.length }} spacing="xs">
      {cards.map((c) => (
        <PickCard
          key={c.condicion}
          label={c.label}
          value={c.value}
          color={c.color}
          hint={
            c.condicion === 'cancelada' ? 'Fuera del total' : c.pct === null ? undefined : `${formatPct(c.pct)} del total`
          }
          active={isActive(c.filter)}
          onClick={() =>
            // Otra vez sobre la tarjeta activa, quita el filtro. «Cumplida» filtra por estado completada (ambas).
            onFilters(
              isActive(c.filter)
                ? { ...filters, estado: undefined, condicion: undefined }
                : { ...filters, estado: undefined, condicion: undefined, ...c.filter },
            )
          }
        />
      ))}
    </SimpleGrid>
  )
}

interface CardProps {
  s: DashboardSummary
  filters: DashboardFilters
  onFilters: (f: DashboardFilters) => void
}

// ---------- gráficos ----------

export function ChartCard({ title, subtitle, children }: { title: string; subtitle?: string; children: ReactNode }) {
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

export function DataTable({ label, children }: { label: string; children: ReactNode }) {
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

/** Distrito y finca: % de avance por grupo (de mayor a menor, como el tablero de Excel del cliente), con el % en la
 * barra (fuera del relleno si no cabe) y el conteo al lado. Sin tope: la lista crece con la cantidad. */
function PlaceProgress({ groups, label, onPick }: { groups: GroupData[]; label: string; onPick: (v: string) => void }) {
  const rows = progressRows(groups)
  return (
    <Stack gap={6} role="list" aria-label={`Avance por ${label}`}>
      {rows.map((r) => (
        <UnstyledButton
          key={r.valor}
          role="listitem"
          onClick={() => onPick(r.valor)}
          aria-label={`${r.nombre}: ${formatPct(r.avance)} de avance, ${r.completadas} de ${r.total} completadas`}
        >
          <PlaceBar row={r} />
        </UnstyledButton>
      ))}
    </Stack>
  )
}

/** Una fila: el nombre hace salto de línea (nunca se corta) y el % va dentro de la barra solo si cabe. */
function PlaceBar({ row: r }: { row: ProgressRow }) {
  const { ref, width } = useElementSize()
  const placement = pctLabelPlacement(r.avance, width)
  const pct = formatPct(r.avance)
  return (
    <Group gap="xs" wrap="nowrap" align="center">
      <Text size="sm" w={{ base: 96, sm: 160 }} style={{ flexShrink: 0, overflowWrap: 'anywhere' }} lh={1.25}>
        {r.nombre}
      </Text>
      <div
        ref={ref}
        aria-hidden
        style={{
          position: 'relative',
          flex: 1,
          minWidth: 0,
          height: 22,
          borderRadius: 'var(--mantine-radius-sm)',
          background: 'var(--mantine-color-gray-2)',
          overflow: 'hidden',
        }}
      >
        <div style={{ width: `${r.avance * 100}%`, height: '100%', background: 'var(--mantine-color-verde-7)' }} />
        {placement !== 'aside' && (
          <Text
            span
            size="xs"
            fw={700}
            c={placement === 'inside' ? 'white' : 'dark'}
            style={{
              position: 'absolute',
              top: '50%',
              transform: 'translateY(-50%)',
              whiteSpace: 'nowrap',
              ...(placement === 'inside'
                ? { right: `calc(${(1 - r.avance) * 100}% + 6px)` }
                : { left: `calc(${r.avance * 100}% + 6px)` }),
            }}
          >
            {pct}
          </Text>
        )}
      </div>
      <Text size="xs" w={{ base: 64, sm: 92 }} ta="right" style={{ flexShrink: 0 }}>
        {placement === 'aside' && <b>{pct} · </b>}
        {r.completadas} de {r.total}
      </Text>
    </Group>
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
          <Table.Tr key={r.valor ?? r.nombre}>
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
  opciones,
  scopeOptions,
  filters,
  onFilters,
  hoy,
  kind,
  departments = [],
  evolution,
  children,
}: {
  /** Áreas: sin distrito, finca, categoría ni prioridad, con avance por departamento (pedido del cliente, §4.1). */
  kind: DashboardKind
  /** Tablero de Áreas general: avance por departamento (`departmentGroups`). Sin el gráfico «completadas y sin
   *  completar» por departamento (quitado por el cliente, 2026-12-05). */
  departments?: GroupData[]
  resumen: DashboardSummary
  conteo: Countdown | null
  opciones: FilterOptions
  /** Tablero de planta/departamentos: filtro múltiple "Área" (departamentos y sus áreas). */
  scopeOptions?: ScopeOption[]
  filters: DashboardFilters
  onFilters: (f: DashboardFilters) => void
  hoy: string
  /** Gráfico «Evolución del cumplimiento» (§4.2, `ProgressEvolution`): lo pone quien usa el tablero, con su consulta. */
  evolution?: ReactNode
  /** Lista de acciones del grupo elegido (la pone quien usa el tablero). */
  children?: ReactNode
}) {
  const pick = (k: FilterKey) => (v: string | null) => {
    if (v) onFilters({ ...filters, [k]: v })
  }
  const pickDepartment = (v: string | null) => {
    if (v) onFilters({ ...filters, areas: [v] })
  }
  const scope: DashboardScope = scopeOptions ? 'general' : 'plan'
  const infra = kind === 'infraestructura'
  const charts: ReactNode[] = []
  // Áreas: avance por departamento (como distrito/finca de Infraestructura), sin «Avance por prioridad»
  if (!infra && departments.length > 0)
    charts.push(
      <ChartCard
        key="dep-avance"
        title="Avance por departamento"
        subtitle="Completadas sobre el total (sin canceladas). Rojo menos de 50 %, amarillo de 50 a 79 %, verde 80 % o más."
      >
        <DepartmentGauges rows={departmentGauges(departments)} onPick={pickDepartment} />
        <DataTable label="Ver como tabla">
          <Table striped fz="sm" verticalSpacing={4}>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Departamento</Table.Th>
                <Table.Th ta="right">Avance</Table.Th>
                <Table.Th ta="right">Completadas</Table.Th>
                <Table.Th ta="right">Total</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {departmentGauges(departments).map((r) => (
                <Table.Tr key={r.valor}>
                  <Table.Td>
                    <Anchor component="button" type="button" size="sm" onClick={() => pickDepartment(r.valor)}>
                      {r.nombre}
                    </Anchor>
                  </Table.Td>
                  <Table.Td ta="right">{formatRatio(r.avance)}</Table.Td>
                  <Table.Td ta="right">{r.completadas}</Table.Td>
                  <Table.Td ta="right">{r.total}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </DataTable>
      </ChartCard>,
    )
  if (infra)
    charts.push(
      <ChartCard
        key="prioridad"
        title="Avance por prioridad"
        subtitle="Completadas sobre el total de cada prioridad (sin canceladas)"
      >
        <PriorityProgress groups={resumen.por_prioridad} onPick={(v) => pick('prioridad')(v)} />
      </ChartCard>,
    )
  // Distrito, finca y categoría solo en infraestructura y si las acciones filtradas los usan (nunca "Sin dato")
  if (infra && resumen.por_distrito.length > 0)
    charts.push(
      <ChartCard key="distrito" title="Avance por distrito" subtitle="Completadas sobre el total (sin canceladas)">
        <PlaceProgress groups={resumen.por_distrito} label="distrito" onPick={pick('distrito')} />
      </ChartCard>,
    )
  if (infra && resumen.por_finca.length > 0)
    charts.push(
      <ChartCard key="finca" title="Avance por finca" subtitle="Completadas sobre el total (sin canceladas)">
        <PlaceProgress groups={resumen.por_finca} label="finca" onPick={pick('finca')} />
      </ChartCard>,
    )
  if (infra && resumen.por_categoria.length > 0)
    charts.push(
      <ChartCard key="categoria" title="Por categoría" subtitle="Completadas y sin completar">
        <GroupBars groups={resumen.por_categoria} onPick={pick('categoria')} />
      </ChartCard>,
    )
  return (
    <Stack gap="md">
      <FilterBar
        filters={filters}
        options={opciones}
        scopeOptions={scopeOptions}
        keys={filterSelects(kind, scope)}
        onChange={onFilters}
      />
      <Grid gap="xs" align="stretch" data-top-row>
        <Grid.Col span={{ base: 12, md: 7, xl: 8 }}>
          <CountdownCard c={conteo} />
        </Grid.Col>
        <Grid.Col span={{ base: 12, md: 5, xl: 4 }}>
          <Kpis s={resumen} />
        </Grid.Col>
      </Grid>
      <CardRow title="Por estado">
        <StatusCards s={resumen} filters={filters} onFilters={onFilters} />
      </CardRow>
      <CardRow title="Por condición">
        <ConditionCards s={resumen} filters={filters} onFilters={onFilters} />
      </CardRow>
      <Text size="xs" c="dimmed">
        Calculado al {formatDate(hoy)} (hoy en la planta). Clic en una tarjeta, barra o tabla para ver esas acciones.
      </Text>
      {charts.length > 0 && (
        <SimpleGrid cols={{ base: 1, md: charts.length > 1 ? 2 : 1 }} spacing="md">
          {charts}
        </SimpleGrid>
      )}
      {evolution}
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
