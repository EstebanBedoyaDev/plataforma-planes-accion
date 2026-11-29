import { AppShell, Burger, Button, Group, NavLink, Stack, Text } from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { Link, Outlet, useLocation, useNavigate, useOutletContext } from 'react-router'

import { type Me, useLogout } from '../auth'
import { APP_NAME, LOGO_WHITE } from '../brand'
import { DASHBOARD_TITLE } from '../labels'
import { NotificationBell } from '../components/NotificationBell'

interface MenuItem {
  to: string
  label: string
  visible: boolean
}

/** El menú sale de `me.permisos` (calculados por la API), no del rol: la UI no decide permisos. */
function menuFor(me: Me): MenuItem[] {
  return [
    { to: '/', label: 'Inicio', visible: true },
    { to: '/planes', label: 'Gestión de actividades', visible: me.permisos.ver_planes },
    { to: '/indicadores/areas', label: DASHBOARD_TITLE.areas, visible: me.permisos.ver_tablero_areas },
    {
      to: '/indicadores/infraestructura',
      label: DASHBOARD_TITLE.infraestructura,
      visible: me.permisos.ver_tablero_infraestructura,
    },
    { to: '/calendario', label: 'Calendario', visible: me.permisos.ver_planes },
    { to: '/importar', label: 'Importar', visible: me.permisos.gestionar_planes },
    { to: '/departamentos', label: 'Departamentos', visible: me.permisos.gestionar_departamentos },
    { to: '/usuarios', label: 'Usuarios', visible: me.permisos.gestionar_usuarios },
    { to: '/mi-cuenta', label: 'Mi cuenta', visible: true },
  ].filter((item) => item.visible)
}

export function AppLayout() {
  const me = useOutletContext<Me>()
  const logout = useLogout()
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const [opened, { toggle, close }] = useDisclosure(false)
  const items = menuFor(me)

  return (
    <AppShell
      header={{ height: 56 }}
      navbar={{ width: 220, breakpoint: 'sm', collapsed: { mobile: !opened } }}
      padding="md"
    >
      <AppShell.Header bg="azul.7" c="white" withBorder={false}>
        <Group h="100%" px="md" justify="space-between" wrap="nowrap" gap="sm">
          <Group gap="sm" wrap="nowrap" miw={0}>
            <Burger
              opened={opened}
              onClick={toggle}
              hiddenFrom="sm"
              size="sm"
              color="white"
              aria-label={opened ? 'Cerrar menú' : 'Abrir menú'}
            />
            <Group gap={8} wrap="nowrap" miw={0}>
              <img src={LOGO_WHITE} alt="" width={28} height={28} style={{ flexShrink: 0 }} />
              <Text fw={700} size="md" truncate="end" miw={0}>
                {APP_NAME}
              </Text>
            </Group>
          </Group>
          <Group gap="sm" wrap="nowrap" miw={0}>
            <NotificationBell />
            <Text size="sm" truncate="end" miw={0} title={me.nombre} visibleFrom="xs">
              {me.nombre}
            </Text>
            <Button
              variant="white"
              color="azul.7"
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
      <AppShell.Navbar p="xs" aria-label="Menú principal">
        <Stack gap={4}>
          {items.map((item) => {
            const active = item.to === '/' ? pathname === '/' : pathname.startsWith(item.to)
            return (
              <NavLink
                key={item.to}
                component={Link}
                to={item.to}
                active={active}
                aria-current={active ? 'page' : undefined}
                label={item.label}
                onClick={close}
              />
            )
          })}
        </Stack>
      </AppShell.Navbar>
      <AppShell.Main>
        <Outlet context={me} />
      </AppShell.Main>
    </AppShell>
  )
}
