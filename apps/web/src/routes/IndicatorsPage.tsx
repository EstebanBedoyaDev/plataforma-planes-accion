import { Loader, Stack, Text, Title } from '@mantine/core'
import { lazy, Suspense } from 'react'
import { useOutletContext } from 'react-router'

import type { Me } from '../auth'
import { ErrorAlert } from '../components/ConflictDetails'
import { NoAccess } from '../components/NoAccess'
import { formatCutoff } from '../labels'
import { useIndicators } from '../plans'

// Los gráficos se cargan aparte (el paquete principal ya es grande)
const ScopeDashboard = lazy(() => import('../components/ScopeDashboard'))

/**
 * Tablero de la planta o de un departamento (planes activos), con la tabla por departamento. Qué alcances se ofrecen
 * lo dice la API: el total de planta solo llega a quien ve todos los departamentos.
 */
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
            departments={query.data.departamentos.map((d) => ({ ...d.departamento, dias_aviso: d.dias_aviso }))}
          />
        </Suspense>
      )}
    </Stack>
  )
}
