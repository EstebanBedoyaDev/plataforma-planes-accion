// Tablero de la planta o de un departamento en /indicadores (fase 8). Se carga aparte (gráficos). Qué alcances se
// ofrecen sale de la API (`/indicadores`: la planta solo llega a quien ve todos los departamentos).
import { Anchor, Card, Loader, Select, Stack, Table, Text, Title } from '@mantine/core'
import { useState } from 'react'
import { Link } from 'react-router'

import { countdownText, type DashboardFilters, useScopeDashboard } from '../dashboard'
import { formatDate, formatPct } from '../labels'
import type { DepartmentRef } from '../plans'
import { ConditionBadge } from './ConditionBadge'
import { ErrorAlert } from './ConflictDetails'
import { NO_BASE } from './IndicatorCards'
import { DashboardView } from './Dashboard'

const PLANT = 'planta'

/** Única vista por departamento de /indicadores (antes había además una tarjeta por departamento). */
export default function ScopeDashboard({
  plant,
  departments,
}: {
  plant: boolean
  departments: (DepartmentRef & { dias_aviso: number })[]
}) {
  const options = [
    ...(plant ? [{ value: PLANT, label: 'Toda la planta' }] : []),
    ...departments.map((d) => ({ value: String(d.id), label: `${d.codigo} · ${d.nombre}` })),
  ]
  const warnDays = new Map(departments.map((d) => [d.id, d.dias_aviso]))
  const [scope, setScope] = useState<string>(options[0]?.value ?? PLANT)
  const [filters, setFilters] = useState<DashboardFilters>({})
  const departmentId = scope === PLANT ? null : Number(scope)
  const dash = useScopeDashboard(departmentId, filters, options.length > 0)
  if (!options.length) return null
  const filtered = Object.values(filters).some(Boolean)

  return (
    <Stack gap="md">
      <Select
        label="Tablero de"
        data={options}
        value={scope}
        allowDeselect={false}
        maw={360}
        onChange={(v) => {
          setScope(v ?? options[0].value)
          setFilters({})
        }}
      />
      {dash.isPending && <Loader aria-label="Cargando el tablero" />}
      {dash.isError && <ErrorAlert error={dash.error} />}
      {dash.data && (
        <DashboardView
          resumen={dash.data.resumen}
          conteo={dash.data.conteo_regresivo}
          conteoLabel="Hasta la finalización más próxima"
          opciones={dash.data.opciones}
          filters={filters}
          onFilters={setFilters}
          hoy={dash.data.hoy_planta}
        >
          {dash.data.departamentos.length > 0 && (
            <Card withBorder padding="md" radius="md">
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
                      <Table.Th ta="right">En revisión</Table.Th>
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
                        <Table.Td ta="right">{r.indicadores.en_revision}</Table.Td>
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
