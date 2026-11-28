import { Alert, Button, CopyButton, Group, Stack, Text, TextInput } from '@mantine/core'

import type { Invitation } from '../users'

const EXPIRES_FORMAT = new Intl.DateTimeFormat('es', { dateStyle: 'long', timeStyle: 'short' })

/** Enlace de invitación recién emitido: la API lo devuelve una sola vez (en BD solo queda su hash). */
export function InvitationLink({ invitation, nombre }: { invitation: Invitation; nombre: string }) {
  return (
    <Stack gap="sm">
      <Text size="sm">
        Comparte este enlace con <b>{nombre}</b> para que cree su contraseña. Es personal y de un solo uso.
      </Text>
      <Group gap="xs" wrap="nowrap" align="flex-end">
        <TextInput
          label="Enlace de invitación"
          readOnly
          value={invitation.enlace_invitacion}
          onFocus={(e) => e.currentTarget.select()}
          style={{ flex: 1, minWidth: 0 }}
        />
        <CopyButton value={invitation.enlace_invitacion}>
          {({ copied, copy }) => (
            <Button color={copied ? 'teal' : undefined} onClick={copy} style={{ flexShrink: 0 }}>
              {copied ? 'Copiado' : 'Copiar'}
            </Button>
          )}
        </CopyButton>
      </Group>
      <Text size="sm">Vence el {EXPIRES_FORMAT.format(new Date(invitation.vence))}.</Text>
      <Alert color="yellow" variant="light">
        Se muestra una sola vez. Si se pierde o vence, reemite la invitación desde la lista de usuarios.
      </Alert>
    </Stack>
  )
}
