import { Loader, SimpleGrid, Stack, Text, Title } from '@mantine/core'
import { useOutletContext } from 'react-router'

import type { Me } from '../auth'
import { ActionCard } from '../components/ActionViews'
import { ErrorAlert } from '../components/ConflictDetails'
import { type ActionWithPlan, useActionsToReview, useMyActions } from '../plans'

function ActionSection({
  title,
  query,
  empty,
}: {
  title: string
  query: { isPending: boolean; isError: boolean; error: unknown; data?: ActionWithPlan[] }
  empty: string
}) {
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
          {query.data.map((a) => (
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

  return (
    <Stack gap="lg">
      <Title order={1} size="h2" fw={700}>
        Bienvenido, {me.nombre}
      </Title>
      {me.permisos.gestionar_planes && (
        <ActionSection title="Por revisar" query={toReview} empty="No hay evidencias pendientes de tu revisión." />
      )}
      <ActionSection title="Mis acciones abiertas" query={mine} empty="No tienes acciones abiertas." />
    </Stack>
  )
}
