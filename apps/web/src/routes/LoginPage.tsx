import { Alert, Button, Center, Paper, PasswordInput, Stack, Text, TextInput, Title } from '@mantine/core'
import { type FormEvent, useState } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router'

import { useLogin, useMe } from '../auth'

function safeRedirect(state: unknown): string {
  const from = (state as { from?: unknown } | null)?.from
  // Solo rutas internas: evita redirecciones abiertas tipo //otro-sitio.
  return typeof from === 'string' && from.startsWith('/') && !from.startsWith('//') ? from : '/'
}

function noticeOf(state: unknown): string | null {
  const aviso = (state as { aviso?: unknown } | null)?.aviso
  return typeof aviso === 'string' ? aviso : null
}

export function LoginPage() {
  const me = useMe()
  const login = useLogin()
  const navigate = useNavigate()
  const location = useLocation()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const target = safeRedirect(location.state)
  const notice = noticeOf(location.state)

  if (me.data) return <Navigate to={target} replace />

  function onSubmit(e: FormEvent) {
    e.preventDefault()
    login.mutate({ email, password }, { onSuccess: () => navigate(target, { replace: true }) })
  }

  return (
    <Center mih="100dvh" p="md">
      <Paper withBorder shadow="xs" p={{ base: 'lg', sm: 'xl' }} w="100%" maw={400}>
        <form onSubmit={onSubmit} noValidate>
          <Stack gap="md">
            <div>
              <Title order={1} size="h3" c="verde.7">
                Planes de Acción
              </Title>
              <Text size="sm" c="dimmed">
                Ingresa con tu correo y contraseña
              </Text>
            </div>

            {notice && !login.isError && (
              <Alert color="verde" variant="light">
                {notice}
              </Alert>
            )}

            {login.isError && (
              <Alert color="red" variant="light" role="alert">
                {login.error.message}
              </Alert>
            )}

            <TextInput
              label="Correo"
              type="email"
              autoComplete="username"
              inputMode="email"
              required
              value={email}
              onChange={(e) => setEmail(e.currentTarget.value)}
            />
            <PasswordInput
              label="Contraseña"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.currentTarget.value)}
            />
            <Button type="submit" fullWidth size="md" loading={login.isPending} disabled={!email || !password}>
              Ingresar
            </Button>
          </Stack>
        </form>
      </Paper>
    </Center>
  )
}
