import { Card, Progress, Text } from '@mantine/core'
import type { ReactNode } from 'react'
import { Link } from 'react-router'

import classes from './cards.module.css'

/** Contenido centrado en vertical: en una fila que se estira (cuenta regresiva al lado) no queda un hueco abajo. */
const CENTER = { display: 'flex', flexDirection: 'column', justifyContent: 'center' } as const

/**
 * Tarjeta de indicador (inicio y tableros): etiqueta, valor y pista; con `to`, toda la tarjeta enlaza a la vista
 * filtrada. `progress` (0..1) dibuja la barra del cumplimiento en verde con significado (no sigue a la marca).
 */
export function KpiCard({
  label,
  value,
  hint,
  to,
  color,
  progress,
  linkLabel,
}: {
  label: string
  value: ReactNode
  hint?: string
  to?: string
  /** Color con significado del número (p. ej. «red.8» en atrasadas, solo si hay). */
  color?: string
  progress?: number | null
  /** Nombre accesible del enlace (por defecto «etiqueta: valor»). */
  linkLabel?: string
}) {
  const body = (
    <>
      <Text size="xs" c="dimmed" fw={600} tt="uppercase" lts={0.3}>
        {label}
      </Text>
      <Text ff="heading" fw={700} fz={28} lh={1.2} c={color}>
        {value}
      </Text>
      {progress !== undefined && progress !== null && (
        <Progress value={progress * 100} color="verde.7" size="md" mt={6} aria-hidden />
      )}
      {hint && (
        <Text size="xs" c="dimmed" mt={4}>
          {hint}
        </Text>
      )}
    </>
  )
  if (!to) {
    return (
      <Card withBorder padding="sm" radius="md" h="100%" style={CENTER}>
        {body}
      </Card>
    )
  }
  return (
    <Card
      component={Link}
      to={to}
      withBorder
      padding="sm"
      radius="md"
      className={classes.interactive}
      style={CENTER}
      aria-label={linkLabel ?? `${label}: ${typeof value === 'string' || typeof value === 'number' ? value : ''}`}
    >
      {body}
    </Card>
  )
}
