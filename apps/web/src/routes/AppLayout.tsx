import { AppShell, Button, Group, Text } from '@mantine/core'
import { Outlet, useNavigate, useOutletContext } from 'react-router'

import { type Me, useLogout } from '../auth'

export function AppLayout() {
  const me = useOutletContext<Me>()
  const logout = useLogout()
  const navigate = useNavigate()

  return (
    <AppShell header={{ height: 56 }} padding="md">
      <AppShell.Header bg="verde.7" c="white" withBorder={false}>
        <Group h="100%" px="md" justify="space-between" wrap="nowrap" gap="sm">
          <Text fw={700} size="md" style={{ whiteSpace: 'nowrap', flexShrink: 0 }}>
            Planes de Acción
          </Text>
          <Group gap="sm" wrap="nowrap" miw={0}>
            <Text size="sm" truncate="end" miw={0} title={me.nombre}>
              {me.nombre}
            </Text>
            <Button
              variant="white"
              color="verde.7"
              size="xs"
              style={{ flexShrink: 0 }}
              loading={logout.isPending}
              onClick={() => logout.mutate(undefined, { onSettled: () => navigate('/login', { replace: true }) })}
            >
              Salir
            </Button>
          </Group>
        </Group>
      </AppShell.Header>
      <AppShell.Main>
        <Outlet context={me} />
      </AppShell.Main>
    </AppShell>
  )
}
