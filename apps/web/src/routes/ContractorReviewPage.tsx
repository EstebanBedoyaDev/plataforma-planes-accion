import {
  Anchor,
  Badge,
  Button,
  Card,
  Grid,
  Group,
  Image,
  Loader,
  SegmentedControl,
  Stack,
  Text,
  Textarea,
  TextInput,
  Title,
  UnstyledButton,
} from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { Link, useOutletContext } from 'react-router'

import { downloadFile, fetchBlob } from '../api'
import type { Me } from '../auth'
import { ErrorAlert } from '../components/ConflictDetails'
import { NoAccess } from '../components/NoAccess'
import {
  type InboxItem,
  nextInboxId,
  type RequirementFile,
  requirementFilePath,
  useReviewInbox,
  useReviewSubmission,
} from '../contractors'
import { CONTRACTOR_ANSWER_LABEL, CONTRACTOR_TOPIC_LABEL, formatDate, formatSize, labelOf } from '../labels'

// pdfjs pesa: solo se baja al abrir un PDF
const PdfPreview = lazy(() => import('../components/PdfPreview').then((m) => ({ default: m.PdfPreview })))

/** Imagen desde un blob: la URL `blob:` se crea y se libera en el efecto, directo en el <img>. */
function BlobImage({ blob, alt }: { blob: Blob; alt: string }) {
  const img = useRef<HTMLImageElement>(null)
  useEffect(() => {
    const url = URL.createObjectURL(blob)
    if (img.current) img.current.src = url
    return () => URL.revokeObjectURL(url)
  }, [blob])
  return <Image ref={img} alt={alt} fit="contain" mah={720} />
}

/** Vista previa: PDF en canvas, imagen con blob:. Cada apertura queda en audit_log (`?vista=true`). */
function FilePreview({ file }: { file: RequirementFile }) {
  const blob = useQuery({
    queryKey: ['contractors', 'file', file.id],
    queryFn: () => fetchBlob(requirementFilePath(file.id, true)),
    enabled: file.previsualizable,
    staleTime: Infinity,
    gcTime: 60_000,
    refetchOnWindowFocus: false,
    retry: false,
  })

  if (!file.previsualizable)
    return (
      <Text size="sm" c="dimmed">
        Este tipo de archivo no tiene vista previa: descárgalo para revisarlo.
      </Text>
    )
  if (blob.isLoading) return <Loader size="sm" aria-label="Cargando vista previa" />
  if (!blob.data) return <ErrorAlert error={blob.error} title="No se pudo abrir el archivo" />
  if (file.tipo.startsWith('image/')) return <BlobImage blob={blob.data} alt={`Vista previa: ${file.nombre}`} />
  return (
    <Suspense fallback={<Loader size="sm" aria-label="Cargando vista previa" />}>
      <PdfPreview data={blob.data} />
    </Suspense>
  )
}

function Decision({ item, onDecided }: { item: InboxItem; onDecided: () => void }) {
  const review = useReviewSubmission()
  const [rejecting, setRejecting] = useState(false)
  const [motivo, setMotivo] = useState('')
  // «Vence el» (opcional, solo un «Sí»): llega del envío y el revisor puede fijarlo o corregirlo al aceptar
  const [vence, setVence] = useState(item.envio.vence ?? '')
  const decide = (accept: boolean) =>
    review.mutate(
      { id: item.envio.id, accept, motivo: accept ? undefined : motivo, vence: accept && vence && vence !== item.envio.vence ? vence : undefined },
      { onSuccess: onDecided },
    )

  return (
    <Stack gap="xs">
      <ErrorAlert error={review.error} title="No se pudo guardar la revisión" />
      {rejecting ? (
        <>
          <Textarea
            label="Motivo del rechazo"
            description="Lo verá la gestora para pedirlo de nuevo al contratista."
            required
            autosize
            minRows={2}
            maxLength={500}
            value={motivo}
            onChange={(e) => setMotivo(e.currentTarget.value)}
          />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setRejecting(false)}>
              Cancelar
            </Button>
            <Button color="red" loading={review.isPending} disabled={!motivo.trim()} onClick={() => decide(false)}>
              Rechazar
            </Button>
          </Group>
        </>
      ) : (
        <Group align="flex-end">
          {item.envio.respuesta === 'si' && (
            <TextInput
              type="date"
              size="sm"
              label="Vence el (opcional)"
              value={vence}
              onChange={(e) => setVence(e.currentTarget.value)}
              maw={200}
            />
          )}
          <Button color="green" loading={review.isPending} onClick={() => decide(true)}>
            Aceptar
          </Button>
          <Button color="red" variant="light" onClick={() => setRejecting(true)}>
            Rechazar
          </Button>
        </Group>
      )}
    </Stack>
  )
}

function Detail({ item, onDecided }: { item: InboxItem; onDecided: () => void }) {
  const files = item.envio.archivos
  const [fileId, setFileId] = useState<string>(files[0] ? String(files[0].id) : '')
  const [downloadError, setDownloadError] = useState<unknown>(null)
  const file = files.find((f) => String(f.id) === fileId) ?? files[0]
  const s = item.envio

  return (
    <Card withBorder padding="md" radius="md">
      <Stack gap="sm">
        <Stack gap={2}>
          <Anchor component={Link} to={`/contratistas/${item.contratista.id}`} size="sm">
            {item.contratista.nombre}
          </Anchor>
          <Title order={2} size="h4">
            {item.requisito.nombre}
          </Title>
          <Text size="xs" c="dimmed">
            {item.requisito.texto}
          </Text>
        </Stack>
        <Text size="sm">
          <strong>{labelOf(CONTRACTOR_ANSWER_LABEL, s.respuesta)}</strong>
          {s.compromiso && ` · lo tendrá el ${formatDate(s.compromiso)}`} · subido por {s.enviado_por.nombre}
        </Text>
        {s.nota && <Text size="sm">«{s.nota}»</Text>}
        {files.length > 1 && (
          <SegmentedControl
            size="xs"
            value={String(file?.id ?? '')}
            onChange={setFileId}
            data={files.map((f, i) => ({ value: String(f.id), label: `Archivo ${i + 1}` }))}
          />
        )}
        {file && (
          <Stack gap="xs">
            <Group justify="space-between" gap="xs">
              <Text size="sm" style={{ overflowWrap: 'anywhere' }}>
                {file.nombre} ({formatSize(file.tamano)})
              </Text>
              <Button
                size="compact-xs"
                variant="default"
                onClick={() => {
                  setDownloadError(null)
                  downloadFile(requirementFilePath(file.id), file.nombre).catch(setDownloadError)
                }}
              >
                Descargar
              </Button>
            </Group>
            <ErrorAlert error={downloadError} title="No se pudo descargar el archivo" />
            <FilePreview key={file.id} file={file} />
          </Stack>
        )}
        <Decision key={s.id} item={item} onDecided={onDecided} />
      </Stack>
    </Card>
  )
}

/** Bandeja «Por revisar» (reglas-negocio §11.6): lo de mis temas, lo más antiguo primero. Al decidir, pasa al siguiente. */
export default function ContractorReviewPage() {
  const me = useOutletContext<Me>()
  const allowed = me.permisos.temas_revision.length > 0
  const inbox = useReviewInbox(allowed)
  const [selected, setSelected] = useState<number | null>(null)

  if (!allowed) return <NoAccess />
  const items = inbox.data ?? []
  const current = items.find((i) => i.envio.id === selected) ?? items[0]

  return (
    <Stack gap="md">
      <Anchor component={Link} to="/contratistas" size="sm">
        ← Contratistas
      </Anchor>
      <Title order={1} size="h2">
        Por revisar
      </Title>
      {inbox.isLoading && <Loader aria-label="Cargando" />}
      <ErrorAlert error={inbox.error} />
      {inbox.isSuccess && items.length === 0 && (
        <Text c="dimmed" size="sm">
          No tienes documentos por revisar.
        </Text>
      )}
      {current && (
        <Grid gap="md">
          <Grid.Col span={{ base: 12, md: 4 }}>
            <Stack gap={6} aria-label="Documentos por revisar">
              <Text size="sm" c="dimmed">
                {items.length} {items.length === 1 ? 'documento' : 'documentos'}
              </Text>
              {items.map((i) => (
                <UnstyledButton
                  key={i.envio.id}
                  onClick={() => setSelected(i.envio.id)}
                  aria-current={i.envio.id === current.envio.id}
                  p="xs"
                  style={{
                    borderRadius: 'var(--mantine-radius-sm)',
                    border: '1px solid var(--mantine-color-gray-3)',
                    background: i.envio.id === current.envio.id ? 'var(--mantine-color-gray-1)' : undefined,
                  }}
                >
                  <Text size="sm" fw={600} lineClamp={1}>
                    {i.contratista.nombre}
                  </Text>
                  <Group gap={6} wrap="nowrap">
                    <Badge size="xs" variant="outline" color="gray">
                      {CONTRACTOR_TOPIC_LABEL[i.requisito.tema]}
                    </Badge>
                    <Text size="xs" lineClamp={1}>
                      {i.requisito.nombre}
                    </Text>
                  </Group>
                </UnstyledButton>
              ))}
            </Stack>
          </Grid.Col>
          <Grid.Col span={{ base: 12, md: 8 }}>
            <Detail
              key={current.envio.id}
              item={current}
              onDecided={() =>
                setSelected(
                  nextInboxId(
                    items.map((i) => i.envio.id),
                    current.envio.id,
                  ),
                )
              }
            />
          </Grid.Col>
        </Grid>
      )}
    </Stack>
  )
}
