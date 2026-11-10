import { Alert, Anchor, Button, Center, Paper, PasswordInput, Stack, Text, Title } from '@mantine/core'
import { useMutation } from '@tanstack/react-query'
import { type FormEvent, useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router'

import { api } from '../api'
import { fieldErrors } from '../fieldErrors'

const MIN_PASSWORD = 12

/** El token viaja en el fragmento (#): el navegador no lo envía al servidor, así no queda en logs de acceso. */
function readToken(): string {
  try {
    return decodeURIComponent(window.location.hash.replace(/^#/, '')).trim()
  } catch {
    return '' // fragmento mal formado: se trata como enlace incompleto
  }
}

export function InvitationPage() {
  const navigate = useNavigate()
  // Se lee una vez al montar y se borra enseguida de la URL y del historial (Atrás no lo vuelve a mostrar).
  const [token] = useState(readToken)
  useEffect(() => {
    if (window.location.hash) window.history.replaceState(null, '', window.location.pathname)
  }, [])
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [touched, setTouched] = useState(false)
  const accept = useMutation({
    mutationFn: () =>
      api<void>('/api/v1/invitations/accept', { method: 'POST', body: JSON.stringify({ token, password }) }),
    onSuccess: () => {
      navigate('/login', { replace: true, state: { aviso: 'Contraseña creada. Ya puedes ingresar.' } })
    },
  })

  // Ayudas de captura; la regla la valida el backend.
  const tooShort = password.length > 0 && password.length < MIN_PASSWORD
  const mismatch = touched && confirm !== password
  const errors = fieldErrors(accept.error)

  function onSubmit(e: FormEvent) {
    e.preventDefault()
    setTouched(true)
    if (password.length < MIN_PASSWORD || confirm !== password) return
    accept.mutate()
  }

  return (
    <Center mih="100dvh" p="md">
      <Paper withBorder shadow="xs" p={{ base: 'lg', sm: 'xl' }} w="100%" maw={420}>
        <Stack gap="md">
          <div>
            <Title order={1} size="h3" c="verde.7">
              Planes de Acción
            </Title>
            <Text size="sm" c="dimmed">
              Crea tu contraseña para activar tu cuenta
            </Text>
          </div>

          {!token ? (
            <Alert color="red" variant="light" title="Enlace incompleto">
              Abre el enlace completo que te compartieron. Si no funciona, pide uno nuevo a quien te dio de alta.
            </Alert>
          ) : (
            <form onSubmit={onSubmit} noValidate>
              <Stack gap="md">
                {accept.isError && (
                  <Alert color="red" variant="light" role="alert">
                    {accept.error.message}
                  </Alert>
                )}
                <PasswordInput
                  label="Contraseña nueva"
                  description={`Al menos ${MIN_PASSWORD} caracteres`}
                  autoComplete="new-password"
                  required
                  value={password}
                  error={(tooShort && touched ? `Debe tener al menos ${MIN_PASSWORD} caracteres` : null) ?? errors.password}
                  onChange={(e) => setPassword(e.currentTarget.value)}
                />
                <PasswordInput
                  label="Repite la contraseña"
                  autoComplete="new-password"
                  required
                  value={confirm}
                  error={mismatch ? 'Las contraseñas no coinciden' : null}
                  onChange={(e) => setConfirm(e.currentTarget.value)}
                />
                <Button type="submit" fullWidth size="md" loading={accept.isPending} disabled={!password || !confirm}>
                  Crear contraseña
                </Button>
              </Stack>
            </form>
          )}
          <Anchor component={Link} to="/login" size="sm" ta="center">
            Ir al inicio de sesión
          </Anchor>
        </Stack>
      </Paper>
    </Center>
  )
}
