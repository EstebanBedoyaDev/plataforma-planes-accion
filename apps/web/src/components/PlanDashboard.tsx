// Vista "Tablero" del plan (`/planes/:id?vista=tablero`): se carga aparte (los gráficos no van en el paquete
// principal). La lista bajo el tablero usa las acciones ya cargadas del plan con los mismos filtros.
import { Alert, Loader, Stack, Text, Title } from '@mantine/core'
import { useState } from 'react'

import { type DashboardFilters, hasFilters, matchesFilters, usePlanDashboard } from '../dashboard'
import { usePlanEvolution } from '../evolution'
import { byUrgency } from '../labels'
import type { Action, PlanDetail } from '../plans'
import { ActionCard, ActionTable } from './ActionViews'
import { ErrorAlert } from './ConflictDetails'
import { DashboardView } from './Dashboard'
import { ProgressEvolution } from './ProgressEvolution'

export default function PlanDashboard({ plan, onOpen }: { plan: PlanDetail; onOpen: (a: Action) => void }) {
  const [filters, setFilters] = useState<DashboardFilters>({})
  const dash = usePlanDashboard(plan.id, filters)
  const evolution = usePlanEvolution(plan.id, filters)
  if (dash.isPending) return <Loader aria-label="Cargando el tablero" />
  if (dash.isError) return <ErrorAlert error={dash.error} />
  const d = dash.data
  const filtered = hasFilters(filters)
  const shown = plan.acciones.filter((a) => matchesFilters(a, filters, d.resumen.grupos_estado)).sort(byUrgency)
  return (
    <DashboardView
      resumen={d.resumen}
      conteo={d.conteo_regresivo}
      opciones={d.opciones}
      filters={filters}
      onFilters={setFilters}
      hoy={d.hoy_planta}
      kind={plan.departamento.tipo === 'infraestructura' ? 'infraestructura' : 'areas'}
      evolution={<ProgressEvolution query={evolution} />}
    >
      {!d.fecha_fin && (
        <Alert color="yellow" variant="light">
          Este plan no tiene fecha de finalización: el conteo usa la fecha límite más lejana de sus acciones abiertas.
        </Alert>
      )}
      {filtered && (
        <Stack gap="sm">
          <Title order={3} size="h4">
            Acciones del grupo elegido ({shown.length})
          </Title>
          {shown.length === 0 ? (
            <Text c="dimmed">Ninguna acción coincide con los filtros.</Text>
          ) : (
            <>
              <ActionTable actions={shown} onOpen={onOpen} />
              <Stack hiddenFrom="md" gap="sm">
                {shown.map((a) => (
                  <ActionCard key={a.id} action={a} onOpen={() => onOpen(a)} />
                ))}
              </Stack>
            </>
          )}
        </Stack>
      )}
    </DashboardView>
  )
}
