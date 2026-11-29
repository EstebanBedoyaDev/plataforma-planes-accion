import { Card, Group, Stack, Text, ThemeIcon } from '@mantine/core'
import type { CSSProperties, ReactNode } from 'react'
import { Link } from 'react-router'

import classes from './cards.module.css'

/** Acceso rápido (inicio): ícono, título y descripción; toda la tarjeta es un enlace navegable con teclado. La
 * entrada escalonada usa `index` y se apaga con prefers-reduced-motion. */
export function NavCard({
  to,
  icon,
  title,
  description,
  index = 0,
}: {
  to: string
  icon: ReactNode
  title: string
  description: string
  index?: number
}) {
  return (
    <Card
      component={Link}
      to={to}
      withBorder
      padding="md"
      radius="md"
      className={`${classes.interactive} ${classes.enter}`}
      style={{ '--delay': `${index * 60}ms` } as CSSProperties}
    >
      <Group wrap="nowrap" align="flex-start" gap="sm">
        <ThemeIcon size={40} radius="md" variant="light" color="azul" className={classes.icon} aria-hidden>
          {icon}
        </ThemeIcon>
        <Stack gap={2} miw={0}>
          <Text fw={700} ff="heading">
            {title}
          </Text>
          <Text size="sm" c="dimmed">
            {description}
          </Text>
        </Stack>
      </Group>
    </Card>
  )
}
