import { Loader, SimpleGrid, Stack, Text, Title } from '@mantine/core'
import { useOutletContext } from 'react-router'

import { type Me, useEvidencesEnabled } from '../auth'
import { ActionCard } from '../components/ActionViews'
import { ErrorAlert } from '../components/ConflictDetails'
import { showReview } from '../completion'
import { byUrgency } from '../labels'
import { type ActionWithPlan, useActionsToReview, useMyActions } from '../plans'

function ActionSection({
  title,
  query,
  empty,
  sortByUrgency = false,
}: {
  title: string
  query: { isPending: boolean; isError: boolean; error: unknown; data?: ActionWithPlan[] }
  empty: string
  /** Vencidas primero; si no, el orden de la API (p. ej. "Por revisar": las enviadas antes primero). */
  sortByUrgency?: boolean
}) {
  const items = sortByUrgency && query.data ? [...query.data].sort(byUrgency) : query.data
  return (
    <Stack gap="sm">
      <Title order={2} size="h3">
        {title}
        {query.data && query.data.length > 0 ? ` (${query.data.length})` : ''}
      </Title>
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
    </Stack>
  )
}

export function HomePage() {
  const me = useOutletContext<Me>()
  const mine = useMyActions()
  const toReview = useActionsToReview(me.permisos.gestionar_planes)
  // Con las evidencias apagadas, "Por revisar" solo mientras queden acciones en revisión de antes de apagarlas
  const review = showReview(useEvidencesEnabled(), toReview.data?.length ?? 0)

  return (
    <Stack gap="lg">
      <Title order={1} size="h2" fw={700}>
        Bienvenido, {me.nombre}
      </Title>
      {me.permisos.gestionar_planes && review && (
        <ActionSection title="Por revisar" query={toReview} empty="No hay evidencias pendientes de tu revisión." />
      )}
      <ActionSection title="Mis acciones abiertas" query={mine} empty="No tienes acciones abiertas." sortByUrgency />
    </Stack>
  )
}
