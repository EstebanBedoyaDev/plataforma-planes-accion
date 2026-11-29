import { Alert, Button, Paper, PasswordInput, Stack, Text, Title } from '@mantine/core'
import { type FormEvent, useState } from 'react'
import { useOutletContext } from 'react-router'

import { type Me, useChangePassword } from '../auth'
import { ErrorAlert } from '../components/ConflictDetails'
import { fieldErrors } from '../fieldErrors'

const MIN_LENGTH = 12

/** Mi cuenta: datos de la sesión y «Cambiar mi contraseña» (la API pide la actual y cierra las demás sesiones). */
export function MyAccountPage() {
  const me = useOutletContext<Me>()
  const change = useChangePassword()
  const [actual, setActual] = useState('')
  const [nueva, setNueva] = useState('')
  const [confirmacion, setConfirmacion] = useState('')
  const [done, setDone] = useState(false)
  const errors = fieldErrors(change.error)

  const mismatch = confirmacion !== '' && confirmacion !== nueva
  const complete = actual !== '' && nueva.length >= MIN_LENGTH && confirmacion === nueva

  function onSubmit(e: FormEvent) {
    e.preventDefault()
    if (!complete) return
    setDone(false)
    change.mutate(
      { actual, nueva },
      {
        onSuccess: () => {
          setDone(true)
          setActual('')
          setNueva('')
          setConfirmacion('')
        },
      },
    )
  }

  return (
    <Stack gap="md" maw={520}>
      <Title order={1} size="h2">
        Mi cuenta
      </Title>
      <Text size="sm">
        {me.nombre}
        {me.email ? ` · ${me.email}` : ''}
      </Text>

      <Paper withBorder p="md">
        <form onSubmit={onSubmit} noValidate>
          <Stack gap="sm">
            <Title order={2} size="h4">
              Cambiar mi contraseña
            </Title>
            {done && (
              <Alert variant="light" role="status">
                Contraseña cambiada. Cerramos tus sesiones en otros dispositivos.
              </Alert>
            )}
            <ErrorAlert error={change.error} title="No se pudo cambiar la contraseña" />
            <PasswordInput
              label="Contraseña actual"
              autoComplete="current-password"
              required
              value={actual}
              error={errors.actual}
              onChange={(e) => setActual(e.currentTarget.value)}
            />
            <PasswordInput
              label="Nueva contraseña"
              description={`Al menos ${MIN_LENGTH} caracteres`}
              autoComplete="new-password"
              required
              value={nueva}
              error={errors.nueva}
              onChange={(e) => setNueva(e.currentTarget.value)}
            />
            <PasswordInput
              label="Repite la nueva contraseña"
              autoComplete="new-password"
              required
              value={confirmacion}
              error={mismatch ? 'No coincide con la nueva contraseña' : undefined}
              onChange={(e) => setConfirmacion(e.currentTarget.value)}
            />
            <Text size="xs" c="dimmed">
              Seguirás con la sesión abierta aquí; en tus otros dispositivos tendrás que entrar de nuevo.
            </Text>
            <Button type="submit" loading={change.isPending} disabled={!complete} style={{ alignSelf: 'flex-start' }}>
              Cambiar contraseña
            </Button>
          </Stack>
        </form>
      </Paper>
    </Stack>
  )
}
