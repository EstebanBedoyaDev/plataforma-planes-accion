import { Anchor, Card, Grid, Group, Loader, Progress, SimpleGrid, Stack, Text, Title } from '@mantine/core'
import { IconBuildingFactory2, IconCalendarEvent, IconChartBar, IconFileImport } from '@tabler/icons-react'
import type { ReactNode } from 'react'
import { Link, useOutletContext } from 'react-router'

import { type Me, useEvidencesEnabled } from '../auth'
import { useCalendar } from '../calendar'
import { ActionCard } from '../components/ActionViews'
import { ConditionBadge } from '../components/ConditionBadge'
import { ErrorAlert } from '../components/ConflictDetails'
import { CountdownCard } from '../components/CountdownCard'
import { KpiCard } from '../components/KpiCard'
import { NavCard } from '../components/NavCard'
import { type DashboardKind, filtersToSearch, useScopeDashboard } from '../dashboard'
import { entryCards, formatToday, upcomingDue, upcomingRange } from '../home'
import { byUrgency, DASHBOARD_TITLE, DEPARTMENT_KIND_LABEL, formatDate, formatPct } from '../labels'
import {
  type ActionWithPlan,
  type DepartmentIndicators,
  useActionsToReview,
  useIndicators,
  useMyActions,
} from '../plans'

const NO_BASE_SHORT = 'Sin exigibles'

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Stack gap="sm" component="section" aria-label={title}>
      <Title order={2} size="h4">
        {title}
      </Title>
      {children}
    </Stack>
  )
}

function ActionSection({
  title,
  query,
  empty,
  sortByUrgency = false,
}: {
  title: string
  query: { isPending: boolean; isError: boolean; error: unknown; data?: ActionWithPlan[] }
  empty: string
  /** Vencidas primero; si no, el orden de la API. */
  sortByUrgency?: boolean
}) {
  const items = sortByUrgency && query.data ? [...query.data].sort(byUrgency) : query.data
  return (
    <Section title={`${title}${query.data && query.data.length > 0 ? ` (${query.data.length})` : ''}`}>
      {query.isPending && <Loader size="sm" aria-label="Cargando" />}
      {query.isError && <ErrorAlert error={query.error} />}
      {query.data && query.data.length === 0 && <Text c="dimmed">{empty}</Text>}
      {query.data && query.data.length > 0 && (
        <SimpleGrid cols={{ base: 1, md: 2 }} spacing="sm">
          {(items ?? []).map((a) => (
            <ActionCard key={a.id} action={a} />
          ))}
        </SimpleGrid>
      )}
    </Section>
  )
}

/** Una fila de tarjetas de entrada por tipo de tablero: cumplimiento a la fecha (KPI principal) y los conteos del
 * alcance del usuario, cada uno enlazado a su tablero con el filtro. */
function EntryRow({ tipo, showTitle }: { tipo: DashboardKind; showTitle: boolean }) {
  const dash = useScopeDashboard(null, {}, true, tipo)
  const base = `/indicadores/${tipo}`
  const title = DEPARTMENT_KIND_LABEL[tipo]
  return (
    <Stack gap="xs" component="section" aria-label={`Resumen de ${title}`}>
      {showTitle && (
        <Title order={2} size="h5" c="dimmed" tt="uppercase" lts={0.3}>
          {title}
        </Title>
      )}
      {dash.isPending && <Loader size="sm" aria-label="Cargando" />}
      {dash.isError && <ErrorAlert error={dash.error} />}
      {dash.data && (
        <SimpleGrid cols={{ base: 2, sm: 3, lg: 6 }} spacing="xs">
          <KpiCard
            label="Cumplimiento a la fecha"
            value={
              dash.data.resumen.indicadores.cumplimiento_a_la_fecha === null
                ? '—'
                : formatPct(dash.data.resumen.indicadores.cumplimiento_a_la_fecha)
            }
            progress={dash.data.resumen.indicadores.cumplimiento_a_la_fecha}
            hint={
              dash.data.resumen.indicadores.cumplimiento_a_la_fecha === null
                ? NO_BASE_SHORT
                : `${dash.data.resumen.indicadores.exigibles_completadas} de ${dash.data.resumen.indicadores.exigibles} exigibles`
            }
            to={base}
            linkLabel={`Cumplimiento a la fecha en ${title}: abrir ${DASHBOARD_TITLE[tipo]}`}
          />
          {entryCards(dash.data.resumen).map((c) => {
            const qs = filtersToSearch(c.filter).toString()
            return (
              <KpiCard
                key={c.key}
                label={c.label}
                value={c.value}
                color={c.color && c.value > 0 ? c.color : undefined}
                to={qs ? `${base}?${qs}` : base}
                linkLabel={`${c.label} en ${title}: ${c.value}. Ver en el tablero`}
              />
            )
          })}
        </SimpleGrid>
      )}
    </Stack>
  )
}

/** Cumplimiento a la fecha y atrasadas de cada departamento visible (sin semáforo: el cliente no fijó umbrales). */
function DepartmentRow({ d }: { d: DepartmentIndicators }) {
  const value = d.indicadores.cumplimiento_a_la_fecha
  return (
    <Card withBorder padding="sm" radius="md">
      <Group justify="space-between" wrap="nowrap" align="flex-start" gap="xs">
        <Text fw={600} lineClamp={2}>
          {d.departamento.nombre}
        </Text>
        <Text fw={700} ff="heading" style={{ whiteSpace: 'nowrap' }}>
          {value === null ? NO_BASE_SHORT : formatPct(value)}
        </Text>
      </Group>
      <Progress
        value={(value ?? 0) * 100}
        color="verde.7"
        size="sm"
        mt={6}
        aria-label={`Cumplimiento a la fecha de ${d.departamento.nombre}: ${value === null ? NO_BASE_SHORT : formatPct(value)}`}
      />
      <Group justify="space-between" mt={6} gap="xs">
        <Text size="sm">
          Atrasadas:{' '}
          <Text span fw={700} c={d.indicadores.vencidas ? 'red.8' : undefined}>
            {d.indicadores.vencidas}
          </Text>
        </Text>
        <Group gap="sm">
          <Anchor component={Link} to={`/planes?departamento=${d.departamento.id}`} size="sm">
            Ver plan
          </Anchor>
          <Anchor component={Link} to={`/indicadores/${d.departamento.tipo}?areas=${d.departamento.id}`} size="sm">
            Ver tablero
          </Anchor>
        </Group>
      </Group>
    </Card>
  )
}

function Upcoming({ hoy }: { hoy: string }) {
  const range = upcomingRange(hoy)
  const cal = useCalendar({ range, departamentoId: null, soloMias: false })
  const items = cal.data ? upcomingDue(cal.data.entradas, hoy) : []
  return (
    <Section title="Próximos vencimientos (7 días)">
      {cal.isPending && <Loader size="sm" aria-label="Cargando" />}
      {cal.isError && <ErrorAlert error={cal.error} />}
      {cal.data && items.length === 0 && <Text c="dimmed">Nada vence en los próximos 7 días.</Text>}
      {items.length > 0 && (
        <Card withBorder padding={0} radius="md">
          <Stack gap={0}>
            {items.map((e, i) => (
              <Group
                key={e.accion_id}
                justify="space-between"
                wrap="wrap"
                gap="xs"
                p="sm"
                style={i ? { borderTop: '1px solid var(--mantine-color-gray-2)' } : undefined}
              >
                <Stack gap={2} miw={0} style={{ flex: '1 1 14rem' }}>
                  <Anchor component={Link} to={`/planes/${e.plan_id}?accion=${e.accion_id}`} size="sm" fw={600}>
                    N.º {e.seq} · {e.departamento.codigo} · {e.plan_titulo}
                  </Anchor>
                  <Text size="sm" lineClamp={1}>
                    {e.accion}
                  </Text>
                </Stack>
                <Group gap="xs" wrap="nowrap">
                  <Text size="sm" style={{ whiteSpace: 'nowrap' }}>
                    {formatDate(e.fecha_limite)}
                  </Text>
                  <ConditionBadge condicion={e.condicion} dias={e.dias_restantes} />
                </Group>
              </Group>
            ))}
          </Stack>
        </Card>
      )}
    </Section>
  )
}

export function HomePage() {
  const me = useOutletContext<Me>()
  const sees = me.permisos.ver_planes
  const indicators = useIndicators(sees)
  const scope = useScopeDashboard(null, {}, sees)
  const mine = useMyActions()
  const evidences = useEvidencesEnabled()
  // «Por revisar» solo existe con las evidencias encendidas (hoy el aprobador marca cumplida)
  const toReview = useActionsToReview(me.permisos.gestionar_planes && evidences)
  const hoy = indicators.data?.hoy_planta ?? scope.data?.hoy_planta
  const kinds = (['areas', 'infraestructura'] as const).filter((k) =>
    k === 'areas' ? me.permisos.ver_tablero_areas : me.permisos.ver_tablero_infraestructura,
  )
  const quick = [
    me.permisos.ver_tablero_areas && {
      to: '/indicadores/areas',
      icon: <IconChartBar size={22} stroke={1.8} />,
      title: DASHBOARD_TITLE.areas,
      description: 'Avance de los planes de los departamentos',
    },
    me.permisos.ver_tablero_infraestructura && {
      to: '/indicadores/infraestructura',
      icon: <IconBuildingFactory2 size={22} stroke={1.8} />,
      title: DASHBOARD_TITLE.infraestructura,
      description: 'Por distrito, finca y categoría',
    },
    sees && {
      to: '/calendario',
      icon: <IconCalendarEvent size={22} stroke={1.8} />,
      title: 'Calendario',
      description: 'Vencimientos del mes',
    },
    me.permisos.gestionar_planes && {
      to: '/importar',
      icon: <IconFileImport size={22} stroke={1.8} />,
      title: 'Importar',
      description: 'Cargar un plan desde Excel (.xlsx)',
    },
  ].filter((x) => !!x)

  return (
    <Stack gap="xl">
      <Grid gap="md" align="stretch">
        <Grid.Col span={{ base: 12, md: scope.data?.conteo_regresivo ? 7 : 12 }}>
          <Stack gap={4} justify="center" h="100%">
            <Title order={1} size="h2" fw={700}>
              Bienvenido, {me.nombre}
            </Title>
            {hoy && (
              <Text c="dimmed" size="sm">
                {formatToday(hoy)}
              </Text>
            )}
          </Stack>
        </Grid.Col>
        {scope.data?.conteo_regresivo && (
          <Grid.Col span={{ base: 12, md: 5 }}>
            <CountdownCard c={scope.data.conteo_regresivo} label="Hasta la finalización más próxima" compact showPlan />
          </Grid.Col>
        )}
      </Grid>

      {kinds.length > 0 && (
        <Stack gap="md">
          {kinds.map((k) => (
            <EntryRow key={k} tipo={k} showTitle={kinds.length > 1} />
          ))}
        </Stack>
      )}

      {quick.length > 0 && (
        <Section title="Accesos rápidos">
          <SimpleGrid cols={{ base: 1, sm: 2, lg: 4 }} spacing="sm">
            {quick.map((q, i) => (
              <NavCard key={q.to} index={i} {...q} />
            ))}
          </SimpleGrid>
        </Section>
      )}

      {evidences && me.permisos.gestionar_planes && (toReview.data?.length ?? 0) > 0 && (
        <ActionSection title="Por revisar" query={toReview} empty="" />
      )}

      {sees && (
        <Section title="Cumplimiento por departamento">
          {indicators.isPending && <Loader size="sm" aria-label="Cargando" />}
          {indicators.isError && <ErrorAlert error={indicators.error} />}
          {indicators.data && indicators.data.departamentos.length === 0 && (
            <Text c="dimmed">No hay departamentos para mostrar.</Text>
          )}
          {indicators.data && indicators.data.departamentos.length > 0 && (
            <SimpleGrid cols={{ base: 1, md: 2, xl: 3 }} spacing="sm">
              {indicators.data.departamentos.map((d) => (
                <DepartmentRow key={d.departamento.id} d={d} />
              ))}
            </SimpleGrid>
          )}
        </Section>
      )}

      {sees && hoy && <Upcoming hoy={hoy} />}

      {(mine.isPending || (mine.data?.length ?? 0) > 0 || !me.permisos.gestionar_planes) && (
        <ActionSection
          title="Mis acciones abiertas"
          query={mine}
          empty="No tienes acciones abiertas."
          sortByUrgency
        />
      )}
    </Stack>
  )
}
