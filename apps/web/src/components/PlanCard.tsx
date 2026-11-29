import { Card, Group, Progress, Stack, Text } from '@mantine/core'
import type { CSSProperties } from 'react'
import { Link } from 'react-router'

import { daysLeftText } from '../dashboard'
import { daysBetween } from '../dates'
import { formatDate, formatPct } from '../labels'
import type { Plan } from '../plans'
import { PlanStatusBadge } from './PlanStatusBadge'
import classes from './cards.module.css'

/** Tarjeta-botón de «Gestión de actividades»: toda la tarjeta lleva al plan. Datos de la API (indicadores con
 * «hoy» de la planta); los días que faltan se cuentan desde `hoy_planta`, nunca desde el reloj del navegador. */
export function PlanCard({ plan, index = 0 }: { plan: Plan; index?: number }) {
  const ind = plan.indicadores
  const value = ind.cumplimiento_a_la_fecha
  const left = plan.fecha_fin ? daysLeftText(daysBetween(plan.hoy_planta, plan.fecha_fin)) : null
  return (
    <Card
      component={Link}
      to={`/planes/${plan.id}`}
      withBorder
      padding="md"
      radius="md"
      className={`${classes.interactive} ${classes.enter}`}
      style={{ '--delay': `${Math.min(index, 8) * 40}ms` } as CSSProperties}
      aria-label={`${plan.titulo} (${plan.departamento.nombre})`}
    >
      <Stack gap="xs">
        <Group justify="space-between" wrap="nowrap" align="flex-start" gap="xs">
          <Text size="xs" c="dimmed" fw={600} tt="uppercase" lts={0.3} lineClamp={1}>
            {plan.departamento.nombre}
          </Text>
          <PlanStatusBadge estado={plan.estado} />
        </Group>
        <Text ff="heading" fw={700} size="lg" lh={1.25} lineClamp={2}>
          {plan.titulo}
        </Text>
        <div>
          <Group justify="space-between" wrap="nowrap">
            <Text size="xs" c="dimmed" fw={500}>
              Cumplimiento a la fecha
            </Text>
            <Text size="sm" fw={700}>
              {value === null ? 'Sin exigibles' : formatPct(value)}
            </Text>
          </Group>
          <Progress value={(value ?? 0) * 100} color="verde.7" size="sm" mt={4} aria-hidden />
        </div>
        <Group gap="lg">
          <Text size="sm">
            Atrasadas:{' '}
            <Text span fw={700} c={ind.vencidas ? 'red.8' : undefined}>
              {ind.vencidas}
            </Text>
          </Text>
          <Text size="sm">
            Por vencer:{' '}
            <Text span fw={700} c={ind.por_vencer ? 'orange.8' : undefined}>
              {ind.por_vencer}
            </Text>
          </Text>
        </Group>
        <Text size="sm" c="dimmed">
          {plan.fecha_fin ? `Finaliza el ${formatDate(plan.fecha_fin)} · ${left}` : 'Sin fecha de finalización'}
        </Text>
      </Stack>
    </Card>
  )
}
