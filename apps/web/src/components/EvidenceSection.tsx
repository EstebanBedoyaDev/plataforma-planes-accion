import { Badge, Button, FileButton, Group, Modal, Paper, Progress, Stack, Text } from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { useRef, useState } from 'react'

import {
  evidenceDownloadPath,
  useDownload,
  useEvidenceLimits,
  useUploadEvidence,
  useWithdrawEvidence,
} from '../evidences'
import { formatDate, formatSize, labelOf, REVIEW_STATUS_COLOR, REVIEW_STATUS_LABEL } from '../labels'
import type { Action, Evidence } from '../plans'
import { ErrorAlert } from './ConflictDetails'

/**
 * Evidencias de la acción: lista (estado, quién, cuándo, comentario de revisión), descargar y retirar según lo que
 * la API permite a cada evidencia, y subir si `evidencia_subible`. La UI no decide permisos: solo oculta.
 */
export function EvidenceSection({ action }: { action: Action }) {
  const download = useDownload()
  const withdraw = useWithdrawEvidence()
  const [withdrawing, setWithdrawing] = useState<Evidence | null>(null)
  const fullScreen = useMediaQuery('(max-width: 36em)')
  const evidences = action.evidencias
  const hasPending = evidences.some((e) => e.estado_revision === 'pendiente')

  return (
    <Stack gap="xs">
      <Text size="xs" c="dimmed" fw={500}>
        Evidencias{evidences.length ? ` (${evidences.length})` : ''}
      </Text>
      {evidences.length === 0 && (
        <Text size="sm" c="dimmed">
          Sin evidencias todavía.
        </Text>
      )}
      {evidences.map((ev, i) => (
        <EvidenceItem
          key={ev.id}
          ev={ev}
          n={i + 1}
          downloading={download.isPending && download.variables?.path === evidenceDownloadPath(ev.id)}
          onDownload={() =>
            download.mutate({ path: evidenceDownloadPath(ev.id), name: ev.nombre_archivo ?? undefined })
          }
          onWithdraw={() => {
            withdraw.reset()
            setWithdrawing(ev)
          }}
        />
      ))}
      {download.isError && <ErrorAlert error={download.error} />}

      {action.evidencia_subible && <EvidenceUpload action={action} />}
      {action.evidencia_subible && !hasPending && (
        <Text size="xs" c="dimmed">
          Adjunta al menos una evidencia para poder enviar la acción a revisión.
        </Text>
      )}

      <Modal
        opened={withdrawing !== null}
        onClose={() => setWithdrawing(null)}
        title="Retirar evidencia"
        fullScreen={fullScreen}
      >
        {withdrawing && (
          <Stack gap="sm">
            <Text size="sm">
              Se borrará «{withdrawing.nombre_archivo}». El retiro queda registrado. ¿Continuar?
            </Text>
            {withdraw.isError && <ErrorAlert error={withdraw.error} />}
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setWithdrawing(null)}>
                Volver
              </Button>
              <Button
                color="red"
                loading={withdraw.isPending}
                onClick={() => withdraw.mutate(withdrawing.id, { onSuccess: () => setWithdrawing(null) })}
              >
                Retirar
              </Button>
            </Group>
          </Stack>
        )}
      </Modal>
    </Stack>
  )
}

function EvidenceItem({
  ev,
  n,
  downloading,
  onDownload,
  onWithdraw,
}: {
  ev: Evidence
  n: number
  downloading: boolean
  onDownload: () => void
  onWithdraw: () => void
}) {
  const detail = [ev.tipo, ev.tamano !== null ? formatSize(ev.tamano) : null].filter(Boolean).join(' · ')
  return (
    <Paper withBorder p="xs" radius="sm">
      <Stack gap={4}>
        <Group justify="space-between" wrap="nowrap" align="flex-start">
          <Text size="sm" fw={500} style={{ wordBreak: 'break-word' }}>
            {ev.nombre_archivo ?? `Evidencia n.º ${n}`}
            {detail && (
              <Text span size="xs" c="dimmed">
                {' '}
                · {detail}
              </Text>
            )}
          </Text>
          <Badge color={REVIEW_STATUS_COLOR[ev.estado_revision] ?? 'gray'} variant="light" style={{ flexShrink: 0 }}>
            {labelOf(REVIEW_STATUS_LABEL, ev.estado_revision)}
          </Badge>
        </Group>
        <Text size="xs" c="dimmed">
          Subida el {formatDate(ev.fecha_subida)}
          {ev.subida_por ? ` por ${ev.subida_por.nombre}` : ''}
          {ev.revisada_por && ev.fecha_revision
            ? ` · revisada el ${formatDate(ev.fecha_revision)} por ${ev.revisada_por.nombre}`
            : ''}
        </Text>
        {ev.comentario_revision && (
          <Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>
            <Text span size="xs" c="dimmed">
              Comentario de revisión:{' '}
            </Text>
            {ev.comentario_revision}
          </Text>
        )}
        {(ev.descargable || ev.retirable) && (
          <Group gap="xs">
            {ev.descargable && (
              <Button size="xs" variant="light" loading={downloading} onClick={onDownload}>
                Descargar
              </Button>
            )}
            {ev.retirable && (
              <Button size="xs" variant="subtle" color="red" onClick={onWithdraw}>
                Retirar
              </Button>
            )}
          </Group>
        )}
      </Stack>
    </Paper>
  )
}

/** Subir desde el celular (cámara) o desde un archivo, con barra de progreso. Tipos y tamaño, de la API. */
function EvidenceUpload({ action }: { action: Action }) {
  const limits = useEvidenceLimits(true)
  const upload = useUploadEvidence()
  const [tooBig, setTooBig] = useState(false)
  // Mantine no vacía el <input> tras elegir: sin esto, volver a elegir el mismo archivo (reintento tras un error, o
  // tras retirarlo) no dispara "change" y no pasa nada.
  const photoReset = useRef<() => void>(null)
  const fileReset = useRef<() => void>(null)

  function send(file: File | null) {
    photoReset.current?.()
    fileReset.current?.()
    if (!file) return
    upload.reset()
    // Solo para no gastar datos del celular en un archivo que la API rechazaría; la API vuelve a validarlo.
    const max = limits.data?.max_mb
    if (max && file.size > max * 1024 * 1024) {
      setTooBig(true)
      return
    }
    setTooBig(false)
    upload.mutate({ actionId: action.id, file })
  }

  const types = limits.data?.tipos.map((t) => t.tipo).join(', ')
  return (
    <Stack gap={6}>
      <Group gap="xs">
        <FileButton onChange={send} accept="image/jpeg,image/png" capture="environment" resetRef={photoReset}>
          {(props) => (
            <Button {...props} size="xs" hiddenFrom="sm" disabled={upload.isPending || !limits.data}>
              Tomar foto
            </Button>
          )}
        </FileButton>
        <FileButton onChange={send} accept={limits.data?.accept} resetRef={fileReset}>
          {(props) => (
            <Button {...props} size="xs" variant="light" disabled={upload.isPending || !limits.data}>
              Adjuntar evidencia
            </Button>
          )}
        </FileButton>
      </Group>
      {limits.data && (
        <Text size="xs" c="dimmed">
          {types} · máx. {limits.data.max_mb} MB por archivo
        </Text>
      )}
      {limits.isError && <ErrorAlert error={limits.error} />}
      {upload.isPending && (
        <Progress value={Math.round(upload.progress * 100)} animated aria-label="Subiendo evidencia" />
      )}
      {tooBig && limits.data && (
        <Text size="sm" c="red">
          El archivo supera el máximo de {limits.data.max_mb} MB.
        </Text>
      )}
      {upload.isError && <ErrorAlert error={upload.error} />}
    </Stack>
  )
}
