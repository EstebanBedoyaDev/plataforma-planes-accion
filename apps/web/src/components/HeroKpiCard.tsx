import { Card, Group, Paper, Progress, Text, ThemeIcon } from '@mantine/core'
import type { ReactNode } from 'react'
import { Link } from 'react-router'

import classes from './cards.module.css'

/**
 * Tarjeta grande del encabezado del inicio (fase 11, ref. 02): etiqueta de color, ícono, título, número grande y un pie
 * con su pista. `color` es un color con significado (rojo vencidas, naranja por vencer…; nunca el de la marca); el
 * cumplimiento lleva su barra verde. Con `to`, toda la tarjeta enlaza a la vista filtrada.
 */
export function HeroKpiCard({
  eyebrow,
  title,
  value,
  icon,
  color,
  foot,
  side,
  progress,
  to,
  linkLabel,
}: {
  eyebrow: string
  title: string
  value: ReactNode
  icon: ReactNode
  color: string
  /** Pie de la tarjeta (recuadro claro del mismo color). */
  foot?: ReactNode
  /** Texto pequeño junto al número («acciones», «+3,2 pts»…). */
  side?: ReactNode
  progress?: number | null
  to?: string
  linkLabel?: string
}) {
  const body = (
    <>
      <Group justify="space-between" align="flex-start" wrap="nowrap" gap="xs">
        <div>
          <Text size="xs" fw={700} tt="uppercase" lts={0.4} c={`${color}.8`}>
            {eyebrow}
          </Text>
          <Text fw={600} size="sm" mt={2}>
            {title}
          </Text>
        </div>
        <ThemeIcon variant="light" color={color} size={36} radius="md" aria-hidden>
          {icon}
        </ThemeIcon>
      </Group>
      <Group gap={8} align="baseline" mt="xs" wrap="nowrap">
        <Text ff="heading" fw={800} fz={36} lh={1.1} c={`${color}.8`}>
          {value}
        </Text>
        {side && (
          <Text size="xs" c="dimmed">
            {side}
          </Text>
        )}
      </Group>
      {progress !== undefined && progress !== null && (
        <Progress value={progress * 100} color="verde.7" size="md" mt={6} aria-hidden />
      )}
      {foot && (
        <Paper bg={`${color}.0`} c={`${color}.9`} radius="sm" px="xs" py={6} mt="sm" fz="xs" fw={500}>
          {foot}
        </Paper>
      )}
    </>
  )
  const style = { borderTop: `3px solid var(--mantine-color-${color}-6)` }
  if (!to) {
    return (
      <Card withBorder padding="md" radius="md" h="100%" style={style}>
        {body}
      </Card>
    )
  }
  return (
    <Card
      component={Link}
      to={to}
      withBorder
      padding="md"
      radius="md"
      h="100%"
      className={classes.interactive}
      style={style}
      aria-label={linkLabel}
    >
      {body}
    </Card>
  )
}
