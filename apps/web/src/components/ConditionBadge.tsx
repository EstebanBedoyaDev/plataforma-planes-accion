import { Badge } from '@mantine/core'

import { FULL_BADGE } from '../badges'
import { CONDITION_COLOR, conditionText } from '../labels'

/** Condición calculada por la API. Siempre con texto ("Vencida hace 3 días"): el color nunca es la única señal. */
export function ConditionBadge({ condicion, dias }: { condicion: string; dias: number | null }) {
  return (
    <Badge
      component="span"
      color={CONDITION_COLOR[condicion] ?? 'gray'}
      variant="light"
      tt="none"
      style={{ whiteSpace: 'nowrap' }}
      styles={FULL_BADGE}
    >
      {conditionText(condicion, dias)}
    </Badge>
  )
}
