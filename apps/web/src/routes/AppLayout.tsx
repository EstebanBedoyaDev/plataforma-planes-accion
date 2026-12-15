import { ActionIcon, Alert, AppShell, Avatar, Burger, Button, Group, NavLink, Stack, Text } from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import {
  IconBuildingFactory2,
  IconCalendarEvent,
  IconChartBar,
  IconFileImport,
  IconHome,
  IconListCheck,
  IconLogout,
  IconMailOff,
  IconSitemap,
  IconTruck,
  IconUserCircle,
  IconUsers,
} from '@tabler/icons-react'
import type { ReactNode } from 'react'
import { Link, Outlet, useLocation, useNavigate, useOutletContext } from 'react-router'

import { type Me, useLogout } from '../auth'
import { APP_NAME, LOGO_WHITE } from '../brand'
import { initials } from '../initials'
import { DASHBOARD_TITLE } from '../labels'
import { NotificationBell } from '../components/NotificationBell'
import { mailAlertText, useMailHealth } from '../mailHealth'

interface MenuItem {
  to: string
  label: string
  icon: ReactNode
  visible: boolean
}

const icon = (Icon: typeof IconHome) => <Icon size={18} stroke={1.8} aria-hidden />

/** El menú sale de `me.permisos` (calculados por la API), no del rol: la UI no decide permisos. */
function menuFor(me: Me): MenuItem[] {
  return [
    { to: '/', label: 'Inicio', icon: icon(IconHome), visible: true },
    { to: '/planes', label: 'Gestión de actividades', icon: icon(IconListCheck), visible: me.permisos.ver_planes },
    {
      to: '/indicadores/areas',
      label: DASHBOARD_TITLE.areas,
      icon: icon(IconChartBar),
      visible: me.permisos.ver_tablero_areas,
    },
    {
      to: '/indicadores/infraestructura',
      label: DASHBOARD_TITLE.infraestructura,
      icon: icon(IconBuildingFactory2),
      visible: me.permisos.ver_tablero_infraestructura,
    },
    { to: '/calendario', label: 'Calendario', icon: icon(IconCalendarEvent), visible: me.permisos.ver_planes },
    { to: '/importar', label: 'Importar', icon: icon(IconFileImport), visible: me.permisos.gestionar_planes },
    { to: '/contratistas', label: 'Contratistas', icon: icon(IconTruck), visible: me.permisos.ver_contratistas },
    {
      to: '/departamentos',
      label: 'Departamentos',
      icon: icon(IconSitemap),
      visible: me.permisos.gestionar_departamentos,
    },
    { to: '/usuarios', label: 'Usuarios', icon: icon(IconUsers), visible: me.permisos.gestionar_usuarios },
    { to: '/mi-cuenta', label: 'Mi cuenta', icon: icon(IconUserCircle), visible: true },
  ].filter((item) => item.visible)
}

export function AppLayout() {
  const me = useOutletContext<Me>()
  const logout = useLogout()
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const [opened, { toggle, close }] = useDisclosure(false)
  const items = menuFor(me)
  const signOut = () => logout.mutate(undefined, { onSettled: () => navigate('/login', { replace: true }) })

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
              {/* Nombre completo (sin recortar): si no cabe, pasa a dos líneas */}
              <Text fw={700} size="md" lh={1.15} miw={0}>
                {APP_NAME}
              </Text>
            </Group>
          </Group>
          <Group gap="sm" wrap="nowrap" miw={0}>
            <NotificationBell />
            {/* Avatar con iniciales (sin fotos): solo diseño, del color de la marca */}
            <Avatar color="white" variant="white" radius="xl" size={30} visibleFrom="xs" aria-hidden>
              <Text span fz={12} fw={700} c="azul.7">
                {initials(me.nombre)}
              </Text>
            </Avatar>
            <Text size="sm" truncate="end" miw={0} title={me.nombre} visibleFrom="xs">
              {me.nombre}
            </Text>
            <Button
              variant="white"
              color="azul.7"
              size="xs"
              style={{ flexShrink: 0 }}
              visibleFrom="xs"
              loading={logout.isPending}
              onClick={signOut}
            >
              Salir
            </Button>
            {/* En pantallas estrechas, un botón de ícono: deja sitio para el nombre completo */}
            <ActionIcon
              variant="white"
              color="azul.7"
              size="lg"
              hiddenFrom="xs"
              style={{ flexShrink: 0 }}
              aria-label="Salir"
              loading={logout.isPending}
              onClick={signOut}
            >
              <IconLogout size={18} stroke={2} aria-hidden />
            </ActionIcon>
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
                leftSection={item.icon}
                onClick={close}
              />
            )
          })}
        </Stack>
      </AppShell.Navbar>
      <AppShell.Main>
        <MailHealthAlert enabled={me.permisos.ver_estado_correos} />
        <Outlet context={me} />
      </AppShell.Main>
    </AppShell>
  )
}

/** Correos detenidos (2026-12-08): solo el admin y los Aprobadores (`ver_estado_correos`); color de alerta, no de marca. */
function MailHealthAlert({ enabled }: { enabled: boolean }) {
  const health = useMailHealth(enabled)
  const text = enabled ? mailAlertText(health.data) : null
  if (!text) return null
  return (
    <Alert color="red" variant="light" icon={<IconMailOff aria-hidden />} mb="md" role="alert" title={text}>
      Revisa el servidor de correo (contraseña de aplicación o cuota diaria) y el job de avisos. Los avisos siguen en la
      campana.
    </Alert>
  )
}
