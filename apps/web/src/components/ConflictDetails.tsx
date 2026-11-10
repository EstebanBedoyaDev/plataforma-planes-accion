import { Alert, List, Text } from '@mantine/core'

import { ApiError } from '../api'
import { labelOf, PLAN_STATUS_LABEL } from '../labels'

/** Error de una operación; si es un 409 con lista (planes o acciones que lo impiden), la muestra. */
export function ErrorAlert({ error, title }: { error: unknown; title?: string }) {
  if (!error) return null
  const message = error instanceof Error ? error.message : 'Ocurrió un error inesperado'
  const planes = error instanceof ApiError ? error.planes : []
  const acciones = error instanceof ApiError ? error.acciones : []
  return (
    <Alert color="red" variant="light" role="alert" title={title}>
      <Text size="sm">{message}</Text>
      {planes.length > 0 && (
        <>
          <Text size="sm" fw={700} mt="xs">
            Planes sin cerrar
          </Text>
          <List size="sm" spacing={2}>
            {planes.map((p) => (
              <List.Item key={p.id}>
                {p.titulo} · {labelOf(PLAN_STATUS_LABEL, p.estado)}
              </List.Item>
            ))}
          </List>
        </>
      )}
      {acciones.length > 0 && (
        <>
          <Text size="sm" fw={700} mt="xs">
            Acciones abiertas
          </Text>
          <List size="sm" spacing={2}>
            {acciones.map((a) => (
              <List.Item key={a.id}>
                {a.plan} · acción n.º {a.seq}
              </List.Item>
            ))}
          </List>
        </>
      )}
    </Alert>
  )
}
