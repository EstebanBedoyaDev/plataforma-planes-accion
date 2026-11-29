import { Badge } from '@mantine/core'

import { labelOf, PLAN_STATUS_COLOR, PLAN_STATUS_LABEL } from '../labels'

/** Estado del plan con su color con significado (labels.ts). */
export function PlanStatusBadge({ estado }: { estado: string }) {
  return (
    <Badge color={PLAN_STATUS_COLOR[estado] ?? 'gray'} variant="light" style={{ flexShrink: 0 }}>
      {labelOf(PLAN_STATUS_LABEL, estado)}
    </Badge>
  )
}
