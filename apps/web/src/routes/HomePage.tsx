import { Title } from '@mantine/core'
import { useOutletContext } from 'react-router'

import type { Me } from '../auth'

export function HomePage() {
  const me = useOutletContext<Me>()
  return (
    <Title order={1} size="h2" fw={700}>
      Bienvenido, {me.nombre}
    </Title>
  )
}
