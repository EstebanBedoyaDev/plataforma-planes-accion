import {
  ActionIcon,
  Box,
  Button,
  Divider,
  Drawer,
  Group,
  Indicator,
  Loader,
  Popover,
  ScrollArea,
  Stack,
  Text,
  UnstyledButton,
} from '@mantine/core'
import { useDisclosure, useMediaQuery } from '@mantine/hooks'
import { useNavigate } from 'react-router'

import {
  badgeText,
  type NotificationItem,
  notificationContext,
  notificationText,
  notificationTitle,
  timeAgo,
  useBell,
  useMarkAllRead,
  useMarkRead,
  useUnreadCount,
} from '../notifications'
import { ErrorAlert } from './ConflictDetails'

function BellIcon() {
  return (
    <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9" />
      <path d="M10.3 21a1.94 1.94 0 0 0 3.4 0" />
    </svg>
  )
}

function Row({
  item,
  nowMs,
  onOpen,
}: {
  item: NotificationItem
  nowMs: number
  onOpen: (item: NotificationItem) => void
}) {
  const text = notificationText(item)
  return (
    <UnstyledButton
      onClick={() => onOpen(item)}
      p="xs"
      style={{ borderRadius: 4, background: item.leido ? undefined : 'var(--mantine-color-verde-0)' }}
      aria-label={`${notificationTitle(item)}${item.leido ? '' : ' (no leído)'}`}
    >
      <Group justify="space-between" wrap="nowrap" gap="xs" align="flex-start">
        <Text size="sm" fw={item.leido ? 500 : 700}>
          {notificationTitle(item)}
        </Text>
        <Text size="xs" c="dimmed" style={{ whiteSpace: 'nowrap' }}>
          {timeAgo(item.creado, nowMs)}
        </Text>
      </Group>
      <Text size="xs" c="dimmed">
        {notificationContext(item)}
      </Text>
      {text && (
        <Text size="sm" lineClamp={2} fs={item.disponible ? undefined : 'italic'}>
          {text}
        </Text>
      )}
    </UnstyledButton>
  )
}

function BellList({ onDone }: { onDone: () => void }) {
  const navigate = useNavigate()
  const bell = useBell(true)
  const markRead = useMarkRead()
  const markAll = useMarkAllRead()

  const open = (item: NotificationItem) => {
    if (!item.leido) markRead.mutate(item.id)
    onDone()
    navigate(item.enlace)
  }

  if (bell.isPending) return <Loader size="sm" m="md" />
  if (bell.isError) return <ErrorAlert error={bell.error} />
  const items = bell.data.avisos
  return (
    <Stack gap="xs">
      <Group justify="space-between">
        <Text fw={700}>Avisos</Text>
        <Button
          size="compact-xs"
          variant="subtle"
          disabled={bell.data.no_leidas === 0}
          loading={markAll.isPending}
          onClick={() => markAll.mutate()}
        >
          Marcar todas como leídas
        </Button>
      </Group>
      <Divider />
      {items.length === 0 ? (
        <Text size="sm" c="dimmed" p="xs">
          No tienes avisos.
        </Text>
      ) : (
        <ScrollArea.Autosize mah={420} type="auto">
          <Stack gap={4}>
            {items.map((item) => (
              <Row key={item.id} item={item} nowMs={bell.dataUpdatedAt} onOpen={open} />
            ))}
          </Stack>
        </ScrollArea.Autosize>
      )}
    </Stack>
  )
}

/** Campana con contador en la cabecera: Popover en escritorio, Drawer en celular. */
export function NotificationBell() {
  const [opened, { toggle, close }] = useDisclosure(false)
  const mobile = useMediaQuery('(max-width: 48em)')
  const unread = useUnreadCount().data ?? 0
  const label = unread ? `Avisos: ${unread} sin leer` : 'Avisos'

  const trigger = (
    <Indicator label={badgeText(unread)} size={16} color="red" disabled={unread === 0} offset={4}>
      <ActionIcon variant="subtle" color="white" size="lg" onClick={toggle} aria-label={label}>
        <BellIcon />
      </ActionIcon>
    </Indicator>
  )

  if (mobile) {
    return (
      <>
        {trigger}
        <Drawer opened={opened} onClose={close} position="right" size="100%" aria-label="Avisos">
          {opened && <BellList onDone={close} />}
        </Drawer>
      </>
    )
  }
  return (
    <Popover opened={opened} onChange={(o) => !o && close()} width={380} position="bottom-end" shadow="md">
      <Popover.Target>
        <Box>{trigger}</Box>
      </Popover.Target>
      <Popover.Dropdown>{opened && <BellList onDone={close} />}</Popover.Dropdown>
    </Popover>
  )
}
