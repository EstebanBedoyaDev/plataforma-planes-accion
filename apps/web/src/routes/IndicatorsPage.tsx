import { Anchor, Card, Group, Loader, SimpleGrid, Stack, Text, Title } from '@mantine/core'
import { lazy, Suspense } from 'react'
import { Link, useOutletContext } from 'react-router'

import type { Me } from '../auth'
import { ErrorAlert } from '../components/ConflictDetails'
import { ComplianceSummary } from '../components/IndicatorCards'
import { NoAccess } from '../components/NoAccess'
import { formatCutoff } from '../labels'
import { type Indicators, useIndicators } from '../plans'

function Counts({ ind }: { ind: Indicators }) {
  const items: [string, number, string | undefined][] = [
    ['Vencidas', ind.vencidas, ind.vencidas ? 'red.8' : undefined],
    ['Por vencer', ind.por_vencer, ind.por_vencer ? 'orange.8' : undefined],
    ['En revisión', ind.en_revision, undefined],
    ['Total', ind.total, undefined],
  ]
  return (
    <SimpleGrid cols={4} spacing="xs">
      {items.map(([label, value, color]) => (
        <div key={label}>
          <Text size="xs" c="dimmed">
            {label}
          </Text>
          <Text fw={700} c={color}>
            {value}
          </Text>
        </div>
      ))}
    </SimpleGrid>
  )
}

function IndicatorCard({ title, subtitle, ind, link }: { title: string; subtitle: string; ind: Indicators; link?: string }) {
  return (
    <Card withBorder padding="md">
      <Stack gap="sm">
        <Group justify="space-between" align="flex-start" wrap="nowrap">
          <div>
            <Text fw={700}>{title}</Text>
            <Text size="xs" c="dimmed">
              {subtitle}
            </Text>
          </div>
          {link && (
            <Anchor component={Link} to={link} size="sm" style={{ whiteSpace: 'nowrap' }}>
              Ver planes
            </Anchor>
          )}
        </Group>
        <div>
          <Text size="xs" c="dimmed" fw={500} mb={4}>
            Cumplimiento a la fecha
          </Text>
          <ComplianceSummary ind={ind} size="md" />
        </div>
        <Counts ind={ind} />
      </Stack>
    </Card>
  )
}

// Los gráficos se cargan aparte (el paquete principal ya es grande)
const ScopeDashboard = lazy(() => import('../components/ScopeDashboard'))

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`

/** Indicadores por departamento (planes activos) y total de planta cuando la API lo envía. */
export function IndicatorsPage() {
  const me = useOutletContext<Me>()
  const query = useIndicators()

  if (!me.permisos.ver_planes) return <NoAccess />

  return (
    <Stack gap="md">
      <div>
        <Title order={1} size="h2">
          Indicadores
        </Title>
        {query.data && (
          <Text size="sm" c="dimmed">
            {formatCutoff(query.data.hoy_planta)} · acciones de los planes activos
          </Text>
        )}
      </div>
      {query.isPending && <Loader aria-label="Cargando" />}
      {query.isError && <ErrorAlert error={query.error} />}
      {query.data && query.data.departamentos.length === 0 && (
        <Text c="dimmed">No hay departamentos para mostrar.</Text>
      )}
      {query.data && query.data.departamentos.length > 0 && (
        <Suspense fallback={<Loader aria-label="Cargando el tablero" />}>
          <ScopeDashboard
            plant={query.data.planta !== null}
            departments={query.data.departamentos.map((d) => d.departamento)}
          />
        </Suspense>
      )}
      {query.data && query.data.departamentos.length > 0 && (
        <Title order={2} size="h3" mt="md">
          Resumen por departamento
        </Title>
      )}
      {query.data && query.data.departamentos.length > 0 && (
        <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }} spacing="md">
          {query.data.planta && (
            <IndicatorCard
              title="Total de planta"
              subtitle={plural(query.data.departamentos.length, 'departamento', 'departamentos')}
              ind={query.data.planta}
            />
          )}
          {query.data.departamentos.map((d) => (
            <IndicatorCard
              key={d.departamento.id}
              title={`${d.departamento.codigo} · ${d.departamento.nombre}`}
              subtitle={`${plural(d.planes_activos, 'plan activo', 'planes activos')} · aviso a ${plural(d.dias_aviso, 'día', 'días')}`}
              ind={d.indicadores}
              link={`/planes?departamento=${d.departamento.id}`}
            />
          ))}
        </SimpleGrid>
      )}
    </Stack>
  )
}
