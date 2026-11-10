import { Alert } from '@mantine/core'

/** Sección que no corresponde al usuario (el menú no la ofrece y la API respondería 403). */
export function NoAccess() {
  return (
    <Alert color="gray" variant="light" title="Sin acceso">
      No tienes acceso a esta sección.
    </Alert>
  )
}
