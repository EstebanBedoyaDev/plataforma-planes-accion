import { Card, Stack, Text, VisuallyHidden } from '@mantine/core'

import { type Countdown, countdownText } from '../dashboard'
import { formatDate } from '../labels'
import { CountdownCircles } from './CountdownCircles'

/**
 * Cuenta regresiva (tableros e inicio; ajustes del cliente 2026-11-29): solo los círculos Días · Horas · Minutos ·
 * Segundos hasta las 23:59:59 de la fecha meta en la planta y «Faltan N días · dd/mm/aaaa». Sin título, sin nombre
 * del plan ni «Día X de Y». Rojo solo si la API la marca urgente. El lector de pantalla oye «Cuenta regresiva: Faltan
 * N días · fecha» (sin aria-live: no se anuncia cada segundo). Sin fecha meta, el aviso (el inicio no la muestra).
 */
export function CountdownCard({
  c,
  compact = false,
}: {
  c: Countdown | null
  /** Versión del inicio y del celular: círculos pequeños. */
  compact?: boolean
}) {
  if (!c) {
    return (
      <Card withBorder padding="md" radius="md" h="100%" component="section" aria-label="Cuenta regresiva">
        <Text size="sm" c="dimmed">
          Sin fecha de finalización ni acciones abiertas.
        </Text>
      </Card>
    )
  }
  const finished = c.dias < 0
  return (
    <Card
      withBorder
      padding={compact ? 'sm' : 'md'}
      radius="md"
      h="100%"
      component="section"
      aria-label="Cuenta regresiva"
      data-countdown-card
    >
      <Stack gap={compact ? 6 : 'xs'} justify="center" h="100%">
        <VisuallyHidden>
          {countdownText(c)} · {formatDate(c.fecha)}
        </VisuallyHidden>
        {finished ? (
          <Text fw={700} c={c.urgente ? 'red.8' : 'azul.7'} aria-hidden>
            Plan finalizado
          </Text>
        ) : (
          <CountdownCircles fin={c.fin} urgente={c.urgente} size={compact ? 'sm' : 'md'} />
        )}
        <Text size="sm" aria-hidden>
          {countdownText(c)} · {formatDate(c.fecha)}
        </Text>
      </Stack>
    </Card>
  )
}
