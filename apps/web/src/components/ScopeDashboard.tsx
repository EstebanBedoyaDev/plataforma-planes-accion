// Tableros «Indicadores – Áreas» e «Indicadores – Infraestructura» (rediseño 2026-11-29; antes /indicadores). Se
// cargan aparte (gráficos). Abren con todo lo que el usuario ve de ese tipo (la planta o sus departamentos, lo decide
// la API); los filtros van en la URL (enlaces del inicio y «Ver tablero») y el filtro "Área" solo reduce.
import { Anchor, Card, Loader, Stack, Table, Text, Title } from '@mantine/core'
import { Link, useSearchParams } from 'react-router'

import {
  countdownText,
  type DashboardFilters,
  type DashboardKind,
  filtersFromSearch,
  filtersToSearch,
  hasFilters,
  scopeTitle,
  useScopeDashboard,
} from '../dashboard'
import { formatDate, formatPct } from '../labels'
import type { DepartmentRef } from '../plans'
import { ConditionBadge } from './ConditionBadge'
import { ErrorAlert } from './ConflictDetails'
import { NO_BASE } from './IndicatorCards'
import { useEvidencesEnabled } from '../auth'
import { showReview } from '../completion'
import { DashboardView } from './Dashboard'


export default function ScopeDashboard({
  departments,
  tipo,
}: {
  departments: (DepartmentRef & { dias_aviso: number })[]
  tipo: DashboardKind
}) {
  const warnDays = new Map(departments.map((d) => [d.id, d.dias_aviso]))
  const [params, setParams] = useSearchParams()
  const fromUrl = filtersFromSearch(params)
  // En áreas no hay distrito, finca ni categoría: un enlace con esos filtros no los aplica (no se podrían quitar)
  const filters =
    tipo === 'areas' ? { ...fromUrl, distrito: undefined, finca: undefined, categoria: undefined } : fromUrl
  const setFilters = (f: DashboardFilters) => setParams(filtersToSearch(f), { replace: true })
  const dash = useScopeDashboard(null, filters, departments.length > 0, tipo)
  const evidences = useEvidencesEnabled()
  if (!departments.length) return null
  const review = showReview(evidences, ...(dash.data?.departamentos ?? []).map((r) => r.indicadores.en_revision))
  const filtered = hasFilters(filters)

  return (
    <Stack gap="md">
      {dash.data && (
        <Title order={2} size="h4">
          {scopeTitle(dash.data)}
        </Title>
      )}
      {dash.isPending && <Loader aria-label="Cargando el tablero" />}
      {dash.isError && <ErrorAlert error={dash.error} />}
      {dash.data && (
        <DashboardView
          resumen={dash.data.resumen}
          conteo={dash.data.conteo_regresivo}
          conteoLabel="Hasta la finalización más próxima"
          kind={tipo}
          showPlan
          opciones={dash.data.opciones}
          scopeOptions={dash.data.alcances}
          filters={filters}
          onFilters={setFilters}
          hoy={dash.data.hoy_planta}
        >
          {dash.data.departamentos.length > 0 && (
            <Card withBorder padding="md" radius="md" id="por-departamento">
              <Title order={3} size="h5" mb="xs">
                Por departamento (planes activos)
              </Title>
              <Table.ScrollContainer minWidth={820}>
                <Table striped fz="sm">
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Departamento</Table.Th>
                      <Table.Th ta="right">Planes activos</Table.Th>
                      <Table.Th ta="right">Acciones</Table.Th>
                      <Table.Th ta="right">Vencidas</Table.Th>
                      <Table.Th ta="right">Por vencer</Table.Th>
                      {review && <Table.Th ta="right">En revisión</Table.Th>}
                      <Table.Th ta="right">Cumplimiento a la fecha</Table.Th>
                      <Table.Th>Finalización más próxima</Table.Th>
                      <Table.Th />
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {dash.data.departamentos.map((r) => (
                      <Table.Tr key={r.departamento.id}>
                        <Table.Td>
                          <Text size="sm">
                            {r.departamento.codigo} · {r.departamento.nombre}
                          </Text>
                          {warnDays.has(r.departamento.id) && (
                            <Text size="xs" c="dimmed">
                              Aviso a {warnDays.get(r.departamento.id)} días
                            </Text>
                          )}
                        </Table.Td>
                        <Table.Td ta="right">{r.planes_activos}</Table.Td>
                        <Table.Td ta="right">{r.indicadores.total}</Table.Td>
                        <Table.Td ta="right" c={r.indicadores.vencidas ? 'red.8' : undefined}>
                          {r.indicadores.vencidas}
                        </Table.Td>
                        <Table.Td ta="right" c={r.indicadores.por_vencer ? 'orange.8' : undefined}>
                          {r.indicadores.por_vencer}
                        </Table.Td>
                        {review && <Table.Td ta="right">{r.indicadores.en_revision}</Table.Td>}
                        <Table.Td ta="right">
                          {r.indicadores.cumplimiento_a_la_fecha === null ? (
                            <Text size="xs" c="dimmed">
                              {NO_BASE}
                            </Text>
                          ) : (
                            <>
                              <Text size="sm" fw={600}>
                                {formatPct(r.indicadores.cumplimiento_a_la_fecha)}
                              </Text>
                              <Text size="xs" c="dimmed">
                                {r.indicadores.exigibles_completadas} de {r.indicadores.exigibles} exigibles
                              </Text>
                            </>
                          )}
                        </Table.Td>
                        <Table.Td c={r.conteo_regresivo?.urgente ? 'red.8' : undefined}>
                          {r.conteo_regresivo
                            ? `${formatDate(r.conteo_regresivo.fecha)} · ${countdownText(r.conteo_regresivo)}`
                            : '—'}
                        </Table.Td>
                        <Table.Td>
                          <Anchor
                            component={Link}
                            to={`/planes?departamento=${r.departamento.id}`}
                            size="sm"
                            style={{ whiteSpace: 'nowrap' }}
                          >
                            Ver planes
                          </Anchor>
                        </Table.Td>
                      </Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              </Table.ScrollContainer>
            </Card>
          )}
          {filtered && (
            <Card withBorder padding="md" radius="md">
              <Title order={3} size="h5" mb="xs">
                Acciones del grupo elegido ({dash.data.acciones_total})
              </Title>
              {dash.data.acciones.length === 0 ? (
                <Text c="dimmed">Ninguna acción coincide con los filtros.</Text>
              ) : (
                <Stack gap={6}>
                  {dash.data.acciones.map((a) => (
                    <Stack key={a.id} gap={2} pb={6} style={{ borderBottom: '1px solid var(--mantine-color-gray-2)' }}>
                      <Anchor component={Link} to={`/planes/${a.plan_id}?accion=${a.id}`} size="sm" fw={600}>
                        N.º {a.seq} · {a.plan}
                      </Anchor>
                      <Text size="sm" lineClamp={2}>
                        {a.accion}
                      </Text>
                      <Text size="xs" c="dimmed" component="div">
                        <ConditionBadge condicion={a.condicion} dias={null} /> · Fecha límite{' '}
                        {formatDate(a.fecha_limite)} · {a.responsable?.nombre ?? 'Sin responsable'}
                      </Text>
                    </Stack>
                  ))}
                  {dash.data.acciones_total > dash.data.acciones.length && (
                    <Text size="sm" c="dimmed">
                      Se muestran {dash.data.acciones.length} de {dash.data.acciones_total} (las de fecha límite más
                      próxima). Afina los filtros o abre el plan para ver el resto.
                    </Text>
                  )}
                </Stack>
              )}
            </Card>
          )}
        </DashboardView>
      )}
    </Stack>
  )
}
