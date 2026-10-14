import { Alert, Button, Center, Loader, Stack } from '@mantine/core'
import { Navigate, Outlet, useLocation } from 'react-router'

import { useMe } from '../auth'

/** Rutas protegidas: sin sesión redirige a /login recordando la página pedida. */
export function RequireAuth() {
  const me = useMe()
  const location = useLocation()

  if (me.isPending) {
    return (
      <Center h="100dvh">
        <Loader aria-label="Cargando" />
      </Center>
    )
  }
  if (me.isError) {
    return (
      <Center h="100dvh" p="md">
        <Stack maw={360}>
          <Alert color="red" title="No se pudo cargar la sesión">
            {me.error.message}
          </Alert>
          <Button onClick={() => me.refetch()}>Reintentar</Button>
        </Stack>
      </Center>
    )
  }
  if (!me.data) {
    return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />
  }
  return <Outlet context={me.data} />
}
