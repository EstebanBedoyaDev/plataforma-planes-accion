import { Group, Title } from '@mantine/core'

import { APP_NAME, LOGO } from '../brand'

/** Logo + nombre de la app en las pantallas sin sesión (entrada e invitación). */
export function BrandTitle() {
  return (
    <Group gap="sm" wrap="nowrap">
      {/* El nombre va como texto: el logo es decorativo (alt vacío) */}
      <img src={LOGO} alt="" width={40} height={40} style={{ flexShrink: 0 }} />
      <Title order={1} size="h3" c="azul.7">
        {APP_NAME}
      </Title>
    </Group>
  )
}
