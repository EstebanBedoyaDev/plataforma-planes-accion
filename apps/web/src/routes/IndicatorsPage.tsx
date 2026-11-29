import { Loader, Stack, Text, Title } from '@mantine/core'
import { lazy, Suspense } from 'react'
import { Navigate, useOutletContext } from 'react-router'

import type { Me } from '../auth'
import { ErrorAlert } from '../components/ConflictDetails'
import { NoAccess } from '../components/NoAccess'
import type { DashboardKind } from '../dashboard'
import { DASHBOARD_TITLE, formatCutoff } from '../labels'
import { useIndicators } from '../plans'

// Los gráficos se cargan aparte (el paquete principal ya es grande)
const ScopeDashboard = lazy(() => import('../components/ScopeDashboard'))

const CAN_SEE: Record<DashboardKind, (me: Me) => boolean> = {
  areas: (me) => me.permisos.ver_tablero_areas,
  infraestructura: (me) => me.permisos.ver_tablero_infraestructura,
}

/**
 * «Indicadores – Áreas» o «Indicadores – Infraestructura» (rediseño, 2026-11-29): tablero de todo lo que el usuario
 * ve de ese tipo de departamento (planes activos), con la tabla por departamento y el filtro "Área". Qué tableros
 * ve y su alcance los decide la API (`permisos.ver_tablero_*`, `GET /tablero?tipo=`).
 */
export function IndicatorsPage({ tipo }: { tipo: DashboardKind }) {
  const me = useOutletContext<Me>()
  const query = useIndicators()

  if (!CAN_SEE[tipo](me)) return <NoAccess />
  const departments = (query.data?.departamentos ?? []).filter((d) => d.departamento.tipo === tipo)

  return (
    <Stack gap="md">
      <div>
        <Title order={1} size="h2">
          {DASHBOARD_TITLE[tipo]}
        </Title>
        {query.data && (
          <Text size="sm" c="dimmed">
            {formatCutoff(query.data.hoy_planta)} · acciones de los planes activos
          </Text>
        )}
      </div>
      {query.isPending && <Loader aria-label="Cargando" />}
      {query.isError && <ErrorAlert error={query.error} />}
      {query.data && departments.length === 0 && <Text c="dimmed">No hay departamentos para mostrar.</Text>}
      {departments.length > 0 && (
        <Suspense fallback={<Loader aria-label="Cargando el tablero" />}>
          <ScopeDashboard
            tipo={tipo}
            departments={departments.map((d) => ({ ...d.departamento, dias_aviso: d.dias_aviso }))}
          />
        </Suspense>
      )}
    </Stack>
  )
}

/** `/indicadores` (enlaces viejos): al primer tablero que el usuario ve. */
export function IndicatorsRedirect() {
  const me = useOutletContext<Me>()
  if (me.permisos.ver_tablero_areas) return <Navigate to="/indicadores/areas" replace />
  if (me.permisos.ver_tablero_infraestructura) return <Navigate to="/indicadores/infraestructura" replace />
  return <NoAccess />
}
