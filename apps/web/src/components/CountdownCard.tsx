import { Anchor, Card, Group, Progress, Stack, Text, VisuallyHidden } from '@mantine/core'
import { Link } from 'react-router'

import { type Countdown, countdownText, dayOfPlanText } from '../dashboard'
import { formatDate, formatPct } from '../labels'
import { CountdownCircles } from './CountdownCircles'

/**
 * Cuenta regresiva (tableros e inicio; rediseño 2026-11-29): círculos Días · Horas · Minutos · Segundos hasta las
 * 23:59:59 de la fecha meta en la planta, y la barra «Día X de Y». Rojo solo si la API la marca urgente. El lector de
 * pantalla oye «Faltan N días · fecha» (sin aria-live: no se anuncia cada segundo).
 */
export function CountdownCard({
  c,
  label,
  compact = false,
  showPlan = false,
}: {
  c: Countdown | null
  label: string
  /** Versión del inicio y del celular: círculos pequeños, sin «Desde el…». */
  compact?: boolean
  /** Nombre del plan de esa fecha, con enlace a su tablero (tableros generales e inicio). */
  showPlan?: boolean
}) {
  if (!c) {
    return (
      <Card withBorder padding="md" radius="md" h="100%">
        <Text size="xs" c="dimmed" fw={600} tt="uppercase" lts={0.3}>
          {label}
        </Text>
        <Text size="sm" c="dimmed" mt={4}>
          Sin fecha de finalización ni acciones abiertas.
        </Text>
      </Card>
    )
  }
  const finished = c.dias < 0
  const day = dayOfPlanText(c)
  return (
    <Card withBorder padding={compact ? 'sm' : 'md'} radius="md" h="100%" data-countdown-card>
      <Stack gap={compact ? 6 : 'xs'}>
        <div>
          <Text size="xs" c="dimmed" fw={600} tt="uppercase" lts={0.3}>
            {label}
          </Text>
          {showPlan && c.plan && (
            <Anchor component={Link} to={`/planes/${c.plan.id}?vista=tablero`} size="sm" fw={600}>
              {c.plan.titulo}
            </Anchor>
          )}
        </div>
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
        {day && c.transcurrido !== null && (
          <Stack gap={2}>
            <Group justify="space-between" wrap="nowrap">
              <Text size="xs" fw={600}>
                {day}
              </Text>
              <Text size="xs" c="dimmed">
                {formatPct(c.transcurrido)} del tiempo
              </Text>
            </Group>
            <Progress
              value={c.transcurrido * 100}
              size="sm"
              color={c.urgente ? 'red.8' : 'azul.7'}
              aria-label={`Tiempo transcurrido del plan: ${day} (${formatPct(c.transcurrido)})`}
            />
            {!compact && c.inicio && (
              <Text size="xs" c="dimmed">
                Desde el {formatDate(c.inicio)}
              </Text>
            )}
          </Stack>
        )}
      </Stack>
    </Card>
  )
}
