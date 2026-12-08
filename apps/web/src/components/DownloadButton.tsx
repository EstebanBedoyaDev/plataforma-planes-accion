import { Button, type ButtonProps, Stack } from '@mantine/core'
import { useState } from 'react'
import { downloadFile } from '../api'
import { ErrorAlert } from './ConflictDetails'

/** Botón de descarga autorizada (Excel, ZIP): muestra «cargando» y, si falla, el error con ErrorAlert. */
export function DownloadButton({
  path,
  fallbackName,
  label,
  errorTitle,
  ...props
}: ButtonProps & { path: string; fallbackName: string; label: string; errorTitle: string }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const run = () => {
    setError(null)
    setBusy(true)
    downloadFile(path, fallbackName)
      .catch(setError)
      .finally(() => setBusy(false))
  }
  return (
    <Stack gap={4}>
      <Button {...props} loading={busy} onClick={run}>
        {label}
      </Button>
      {error != null && <ErrorAlert error={error} title={errorTitle} />}
    </Stack>
  )
}
