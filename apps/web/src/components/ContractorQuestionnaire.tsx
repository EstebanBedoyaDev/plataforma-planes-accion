import '@mantine/dropzone/styles.css'

import {
  ActionIcon,
  Anchor,
  Badge,
  Button,
  Card,
  FileButton,
  Group,
  Modal,
  Progress,
  SegmentedControl,
  Stack,
  Text,
  Textarea,
  TextInput,
  Title,
  UnstyledButton,
} from '@mantine/core'
import { Dropzone } from '@mantine/dropzone'
import { useMediaQuery } from '@mantine/hooks'
import { IconBrandWhatsapp, IconCamera, IconChevronRight, IconMail, IconTrash, IconUpload } from '@tabler/icons-react'
import { type FormEvent, useState } from 'react'

import { downloadFile } from '../api'
import { isRequestable, mailtoLink, mailtoLinkFor, whatsappLink, whatsappLinkFor } from '../contractorMessages'
import {
  type Answer,
  type Contractor,
  type ContractorStatus,
  defaultQuestionnaireView,
  filterQuestionnaire,
  QUESTIONNAIRE_VIEWS,
  type QuestionnaireView,
  questionnaireViewCounts,
  type Requirement,
  type RequirementFile,
  requirementChip,
  requirementFilePath,
  useAnswerRequirement,
  useReopenSubmission,
  useUploadRequirementFile,
  useWithdrawRequirementFile,
  useWithdrawSubmission,
} from '../contractors'
import { fieldErrors } from '../fieldErrors'
import {
  CONTRACTOR_ANSWER_LABEL,
  CONTRACTOR_STATUS_COLOR,
  CONTRACTOR_STATUS_LABEL,
  CONTRACTOR_TOPIC_LABEL,
  EXPIRY_COLOR,
  EXPIRY_LABEL,
  formatDate,
  formatSize,
  labelOf,
  QUESTIONNAIRE_VIEW_LABEL,
  REQUIREMENT_CHIP_COLOR,
  REQUIREMENT_CHIP_LABEL,
} from '../labels'
import { ErrorAlert } from './ConflictDetails'

/** Tipos que acepta la API (los de las evidencias). El tipo real lo decide el contenido en el servidor. */
const ACCEPT = {
  'application/pdf': ['.pdf'],
  'image/jpeg': ['.jpg', '.jpeg'],
  'image/png': ['.png'],
  'application/vnd.openxmlformats-officedocument.wordprocessingml.document': ['.docx'],
  'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': ['.xlsx'],
}

/** Estado del contratista y barra «N de M requisitos chequeados» (lista y ficha). */
export function ContractorProgress({
  estado,
  chequeados,
  aplicables,
  porVencer = 0,
  vencidos = 0,
}: {
  estado: ContractorStatus
  chequeados: number
  aplicables: number
  /** Documentos aceptados que vencen en 0–30 días y vencidos (etapa 2). */
  porVencer?: number
  vencidos?: number
}) {
  const pct = aplicables ? (chequeados / aplicables) * 100 : 0
  return (
    <Stack gap={4}>
      <Group justify="space-between" gap="xs">
        <Text size="xs" c="dimmed">
          {chequeados} de {aplicables} requisitos chequeados
        </Text>
        <Group gap={4}>
          {vencidos > 0 && (
            <Badge size="sm" variant="light" color={EXPIRY_COLOR.vencido}>
              {vencidos === 1 ? '1 vencido' : `${vencidos} vencidos`}
            </Badge>
          )}
          {porVencer > 0 && (
            <Badge size="sm" variant="light" color={EXPIRY_COLOR.vence_pronto}>
              {`${porVencer} vence${porVencer === 1 ? '' : 'n'} pronto`}
            </Badge>
          )}
          <Badge size="sm" variant="light" color={CONTRACTOR_STATUS_COLOR[estado]}>
            {labelOf(CONTRACTOR_STATUS_LABEL, estado)}
          </Badge>
        </Group>
      </Group>
      <Progress
        value={pct}
        size="sm"
        color={CONTRACTOR_STATUS_COLOR[estado]}
        aria-label={`${chequeados} de ${aplicables} requisitos chequeados`}
      />
    </Stack>
  )
}

/** Botones «Pedir por WhatsApp» y «Pedir por correo»: un clic, con la lista de faltantes. */
export function RequestButtons({ contractor }: { contractor: Contractor }) {
  const wa = whatsappLink(contractor)
  const mail = mailtoLink(contractor)
  if (!wa && !mail) return null
  return (
    <Group gap="xs">
      {wa && (
        <Button
          component="a"
          href={wa}
          target="_blank"
          rel="noopener noreferrer"
          size="xs"
          variant="light"
          color="green"
          leftSection={<IconBrandWhatsapp size={16} />}
        >
          Pedir por WhatsApp
        </Button>
      )}
      {mail && (
        <Button component="a" href={mail} size="xs" variant="light" leftSection={<IconMail size={16} />}>
          Pedir por correo
        </Button>
      )}
    </Group>
  )
}

/** Pedir solo este documento (fase 11): botones compactos de WhatsApp y correo con un mensaje de ese requisito. */
function RequestOne({ contractor, req }: { contractor: Contractor; req: Requirement }) {
  const wa = whatsappLinkFor(contractor, req.nombre)
  const mail = mailtoLinkFor(contractor, req.nombre)
  if (!wa && !mail) return null
  return (
    <Group gap={4} wrap="nowrap">
      {wa && (
        <ActionIcon
          component="a"
          href={wa}
          target="_blank"
          rel="noopener noreferrer"
          size="sm"
          variant="light"
          color="green"
          aria-label={`Pedir por WhatsApp: ${req.nombre}`}
          title="Pedir este documento por WhatsApp"
        >
          <IconBrandWhatsapp size={14} />
        </ActionIcon>
      )}
      {mail && (
        <ActionIcon
          component="a"
          href={mail}
          size="sm"
          variant="light"
          aria-label={`Pedir por correo: ${req.nombre}`}
          title="Pedir este documento por correo"
        >
          <IconMail size={14} />
        </ActionIcon>
      )}
    </Group>
  )
}

type Dialog =
  | { kind: Answer | 'reabrir' | 'retirar'; req: Requirement }
  | { kind: 'quitar'; req: Requirement; file: RequirementFile }
  | null

/** Confirmar «Quitar» un archivo o «Retirar respuesta» (fase 11): lo subido por error, antes de revisarlo. */
function WithdrawConfirm({
  dialog,
  onDone,
}: {
  dialog: { kind: 'retirar'; req: Requirement } | { kind: 'quitar'; req: Requirement; file: RequirementFile }
  onDone: () => void
}) {
  const removeFile = useWithdrawRequirementFile()
  const withdraw = useWithdrawSubmission()
  const m = dialog.kind === 'quitar' ? removeFile : withdraw
  const last = dialog.kind === 'quitar' && (dialog.req.envio?.archivos.length ?? 0) <= 1
  function confirm() {
    if (dialog.kind === 'quitar') removeFile.mutate({ fileId: dialog.file.id }, { onSuccess: onDone })
    else if (dialog.req.envio) withdraw.mutate({ id: dialog.req.envio.id }, { onSuccess: onDone })
  }
  return (
    <Stack gap="sm">
      <Text size="sm" fw={600}>
        {dialog.req.nombre}
      </Text>
      <ErrorAlert
        error={m.error}
        title={dialog.kind === 'quitar' ? 'No se pudo quitar el archivo' : 'No se pudo retirar'}
      />
      <Text size="sm">
        {dialog.kind === 'quitar' ? (
          <>
            Se quitará «{dialog.file.nombre}» y se borrará el archivo.
            {last && ' Es el único: el requisito vuelve a «Lo que falta».'}
          </>
        ) : (
          'Se retirará la respuesta y el requisito vuelve a como estaba antes de enviarla.'
        )}
      </Text>
      <Group justify="flex-end">
        <Button variant="default" onClick={onDone}>
          Cancelar
        </Button>
        <Button color="red" loading={m.isPending} onClick={confirm}>
          {dialog.kind === 'quitar' ? 'Quitar archivo' : 'Retirar respuesta'}
        </Button>
      </Group>
    </Stack>
  )
}

/** Reabrir un requisito aceptado (Aprobador): motivo obligatorio; vuelve a «falta». */
function ReopenForm({ req, onDone }: { req: Requirement; onDone: () => void }) {
  const reopen = useReopenSubmission()
  const [motivo, setMotivo] = useState('')
  function onSubmit(e: FormEvent) {
    e.preventDefault()
    if (req.envio) reopen.mutate({ id: req.envio.id, motivo }, { onSuccess: onDone })
  }
  return (
    <form onSubmit={onSubmit} noValidate>
      <Stack gap="sm">
        <Text size="sm" fw={600}>
          {req.nombre}
        </Text>
        <ErrorAlert error={reopen.error} title="No se pudo reabrir" />
        <Textarea
          label="Motivo para reabrir"
          description="Vuelve a «Lo que falta» y hay que pedirlo de nuevo al contratista."
          required
          autosize
          minRows={2}
          maxLength={500}
          value={motivo}
          error={fieldErrors(reopen.error).motivo}
          onChange={(e) => setMotivo(e.currentTarget.value)}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={onDone}>
            Cancelar
          </Button>
          <Button type="submit" color="red" loading={reopen.isPending} disabled={!motivo.trim()}>
            Reabrir
          </Button>
        </Group>
      </Stack>
    </form>
  )
}

function AnswerForm({
  contractor,
  dialog,
  onDone,
}: {
  contractor: Contractor
  dialog: { kind: Answer; req: Requirement }
  onDone: () => void
}) {
  const answer = useAnswerRequirement()
  const [fecha, setFecha] = useState('')
  const [nota, setNota] = useState('')
  const errors = fieldErrors(answer.error)
  const isNo = dialog.kind === 'no'

  function onSubmit(e: FormEvent) {
    e.preventDefault()
    answer.mutate(
      {
        id: contractor.id,
        clave: dialog.req.clave,
        respuesta: dialog.kind,
        ...(isNo ? { compromiso: fecha } : { nota }),
      },
      { onSuccess: onDone },
    )
  }

  return (
    <form onSubmit={onSubmit} noValidate>
      <Stack gap="sm">
        <Text size="sm" fw={600}>
          {dialog.req.nombre}
        </Text>
        <ErrorAlert error={answer.error} title="No se pudo guardar la respuesta" />
        {isNo ? (
          <TextInput
            type="date"
            label="¿Para cuándo lo tendrá? (fecha de compromiso)"
            required
            max={contractor.cuestionario.tope_compromiso}
            value={fecha}
            error={errors.compromiso}
            onChange={(e) => setFecha(e.currentTarget.value)}
          />
        ) : (
          <Textarea
            label={dialog.kind === 'na' ? '¿Por qué no aplica?' : 'Observación (lo que declara el contratista)'}
            required
            autosize
            minRows={2}
            maxLength={500}
            value={nota}
            error={errors.nota}
            onChange={(e) => setNota(e.currentTarget.value)}
          />
        )}
        <Group justify="flex-end">
          <Button variant="default" onClick={onDone}>
            Cancelar
          </Button>
          <Button type="submit" loading={answer.isPending} disabled={isNo ? !fecha : !nota.trim()}>
            Guardar
          </Button>
        </Group>
      </Stack>
    </form>
  )
}

function SubmissionDetail({ req, onRemove }: { req: Requirement; onRemove: (f: RequirementFile) => void }) {
  const [error, setError] = useState<unknown>(null)
  const s = req.envio
  if (!s || req.aplica !== 'aplica') return null
  return (
    <Stack gap={2}>
      <ErrorAlert error={error} title="No se pudo descargar el archivo" />
      <Text size="xs" c="dimmed">
        {labelOf(CONTRACTOR_ANSWER_LABEL, s.respuesta)}
        {s.compromiso && ` · compromiso ${formatDate(s.compromiso)}`} · {s.enviado_por.nombre},{' '}
        {formatDate(s.enviado_en.slice(0, 10))}
      </Text>
      {s.nota && <Text size="xs">«{s.nota}»</Text>}
      {s.estado === 'rechazado' && s.motivo && (
        <Text size="xs" c="red.8">
          Rechazado: {s.motivo}
        </Text>
      )}
      {s.estado === 'reabierta' && s.motivo_reapertura && (
        <Text size="xs" c="red.8">
          Reabierto{s.reabierto_por ? ` por ${s.reabierto_por.nombre}` : ''}: {s.motivo_reapertura}
        </Text>
      )}
      {s.vence && (
        <Text size="xs" c={req.vencimiento ? `${EXPIRY_COLOR[req.vencimiento]}.8` : 'dimmed'}>
          Vence el {formatDate(s.vence)}
        </Text>
      )}
      {s.archivos.map((f) => (
        <Text key={f.id} size="xs">
          <Anchor
            component="button"
            type="button"
            size="xs"
            onClick={() => {
              setError(null)
              downloadFile(requirementFilePath(f.id), f.nombre).catch(setError)
            }}
          >
            {f.nombre}
          </Anchor>{' '}
          ({formatSize(f.tamano)})
          {f.retirable && (
            <ActionIcon
              size="xs"
              variant="subtle"
              color="red"
              ml={4}
              style={{ verticalAlign: 'middle' }}
              aria-label={`Quitar ${f.nombre}`}
              title="Quitar (subido por error)"
              onClick={() => onRemove(f)}
            >
              <IconTrash size={12} />
            </ActionIcon>
          )}
        </Text>
      ))}
    </Stack>
  )
}

function RequirementBadges({ req, chip }: { req: Requirement; chip: ReturnType<typeof requirementChip> }) {
  return (
    <Group gap={4} wrap="nowrap" style={{ flexShrink: 0 }}>
      {req.vencimiento === 'vence_pronto' && (
        <Badge variant="light" color={EXPIRY_COLOR.vence_pronto}>
          {EXPIRY_LABEL.vence_pronto}
        </Badge>
      )}
      <Badge variant="light" color={REQUIREMENT_CHIP_COLOR[chip]}>
        {labelOf(REQUIREMENT_CHIP_LABEL, chip)}
      </Badge>
    </Group>
  )
}

function RequirementRow({
  contractor,
  req,
  onDialog,
  onTouch,
  collapsible,
}: {
  contractor: Contractor
  req: Requirement
  onDialog: (d: Dialog) => void
  /** Avisa que se respondió o se subió algo: el requisito sigue a la vista aunque ya no entre en el filtro. */
  onTouch: (clave: string) => void
  /** En el celular: plegado, con el nombre y el chip a la vista; lo demás al tocarlo. */
  collapsible: boolean
}) {
  const upload = useUploadRequirementFile()
  const [vence, setVence] = useState('')
  const [showExpiry, setShowExpiry] = useState(false) // solo lo piden licencias, patente, DPI, RTU…
  const [progress, setProgress] = useState<string | null>(null)
  const [open, setOpen] = useState(false)
  const chip = requirementChip(req)
  const allows = (a: Answer) => req.respuestas_permitidas.includes(a)
  const expanded = !collapsible || open
  const ask = (kind: Answer | 'reabrir' | 'retirar') => {
    onTouch(req.clave)
    onDialog({ kind, req })
  }
  const requestable = contractor.editable && req.aplica === 'aplica' && isRequestable(chip)

  async function send(files: File[]) {
    onTouch(req.clave)
    upload.reset()
    // Uno por petición y en orden: el primero crea el envío y los demás se suman (tope de cuerpo de una evidencia)
    for (const [i, file] of files.entries()) {
      setProgress(files.length > 1 ? `Subiendo ${i + 1} de ${files.length}…` : 'Subiendo…')
      try {
        await upload.mutateAsync({ id: contractor.id, clave: req.clave, file, vence: vence || undefined })
      } catch {
        break // el error queda en `upload.error`
      }
    }
    setProgress(null)
  }

  return (
    <Stack
      gap={6}
      py="xs"
      role="group"
      aria-label={req.nombre}
      style={{ borderTop: '1px solid var(--mantine-color-gray-3)' }}
    >
      {collapsible ? (
        <UnstyledButton onClick={() => setOpen((o) => !o)} aria-expanded={open}>
          <Group justify="space-between" align="center" wrap="nowrap" gap="xs">
            <Group gap={4} wrap="nowrap" style={{ minWidth: 0 }}>
              <IconChevronRight
                size={16}
                style={{ flexShrink: 0, transform: open ? 'rotate(90deg)' : undefined, transition: 'transform 150ms' }}
              />
              <Text size="sm" fw={600}>
                {req.nombre}
              </Text>
            </Group>
            <RequirementBadges req={req} chip={chip} />
          </Group>
        </UnstyledButton>
      ) : (
        <Group justify="space-between" align="flex-start" wrap="nowrap" gap="xs">
          <Stack gap={0} style={{ minWidth: 0 }}>
            <Text size="sm" fw={600}>
              {req.nombre}
            </Text>
            <Text size="xs" c="dimmed" lineClamp={3}>
              {req.texto}
            </Text>
          </Stack>
          <Group gap={6} wrap="nowrap" style={{ flexShrink: 0 }}>
            {requestable && <RequestOne contractor={contractor} req={req} />}
            <RequirementBadges req={req} chip={chip} />
          </Group>
        </Group>
      )}
      {collapsible && open && (
        <Text size="xs" c="dimmed">
          {req.texto}
        </Text>
      )}
      {collapsible && open && requestable && <RequestOne contractor={contractor} req={req} />}
      {expanded && (
        <SubmissionDetail
          req={req}
          onRemove={(file) => {
            onTouch(req.clave)
            onDialog({ kind: 'quitar', req, file })
          }}
        />
      )}
      {expanded && (req.reabrible || req.retirable) && (
        <Group gap="xs">
          {req.reabrible && (
            <Button size="compact-xs" variant="subtle" color="red" onClick={() => ask('reabrir')}>
              Reabrir
            </Button>
          )}
          {req.retirable && (
            <Button size="compact-xs" variant="subtle" color="red" onClick={() => ask('retirar')}>
              Retirar respuesta
            </Button>
          )}
        </Group>
      )}
      {expanded && req.respondible && (
        <Stack gap={6}>
          <ErrorAlert error={upload.error} title="No se pudo subir el archivo" />
          {showExpiry || vence ? (
            <TextInput
              type="date"
              size="xs"
              label="Vence el (opcional)"
              description="Licencias, patente, DPI, RTU…: indícalo antes de subir el archivo."
              value={vence}
              onChange={(e) => setVence(e.currentTarget.value)}
              maw={260}
            />
          ) : (
            <Group>
              <Button size="compact-xs" variant="subtle" onClick={() => setShowExpiry(true)}>
                + Vence el
              </Button>
            </Group>
          )}
          <Dropzone
            onDrop={(files) => void send(files)}
            accept={ACCEPT}
            multiple
            loading={progress !== null}
            p="xs"
            aria-label={`Subir archivos: ${req.nombre}`}
          >
            <Group gap="xs" justify="center" style={{ pointerEvents: 'none' }}>
              <IconUpload size={18} />
              <Text size="xs">
                {req.envio?.estado === 'por_revisar' && req.envio.respuesta === 'si'
                  ? 'Agregar más archivos (arrastra o haz clic)'
                  : 'Arrastra los archivos o haz clic para elegirlos'}
              </Text>
            </Group>
          </Dropzone>
          {progress && (
            <Text size="xs" c="dimmed">
              {progress}
            </Text>
          )}
          <Group gap="xs">
            <FileButton onChange={(f) => f && void send([f])} accept="image/*" capture="environment">
              {(props) => (
                <Button {...props} size="compact-xs" variant="default" leftSection={<IconCamera size={14} />}>
                  Tomar foto
                </Button>
              )}
            </FileButton>
            {allows('no') && (
              <Button size="compact-xs" variant="default" onClick={() => ask('no')}>
                No lo tiene
              </Button>
            )}
            {allows('na') && (
              <Button size="compact-xs" variant="default" onClick={() => ask('na')}>
                No aplica
              </Button>
            )}
            {!req.exige_archivo && (
              <Button size="compact-xs" variant="subtle" onClick={() => ask('si')}>
                Sí, sin archivo
              </Button>
            )}
          </Group>
        </Stack>
      )}
    </Stack>
  )
}

/** Cuestionario CUM-FOR-RSPO-01 en la ficha: por sección, un renglón por requisito (reglas-negocio §11.5). */
export function ContractorQuestionnaire({ contractor, reviews }: { contractor: Contractor; reviews: boolean }) {
  const [dialog, setDialog] = useState<Dialog>(null)
  const mobile = useMediaQuery('(max-width: 48em)')
  const q = contractor.cuestionario
  const [view, setView] = useState<QuestionnaireView>(() =>
    defaultQuestionnaireView({ manages: contractor.editable, reviews }),
  )
  // Lo que se respondió o subió en esta vista sigue a la vista hasta cambiar de filtro
  const [touched, setTouched] = useState<ReadonlySet<string>>(new Set())
  const touch = (clave: string) => setTouched((t) => (t.has(clave) ? t : new Set(t).add(clave)))
  const counts = questionnaireViewCounts(q.secciones, q.por_revisar_propios)
  const sections = filterQuestionnaire(q.secciones, view, touched, q.por_revisar_propios)
  const title =
    dialog &&
    (dialog.kind === 'reabrir'
      ? 'Reabrir requisito'
      : dialog.kind === 'quitar'
        ? 'Quitar archivo'
        : dialog.kind === 'retirar'
          ? 'Retirar respuesta'
          : dialog.kind === 'no'
            ? 'No lo tiene'
            : dialog.kind === 'na'
              ? 'No aplica'
              : 'Sí, sin archivo')

  return (
    <Card withBorder padding="md" radius="md">
      <Stack gap="sm">
        <Group justify="space-between" align="flex-end">
          <Title order={2} size="h4">
            Cuestionario {q.codigo} v{q.version}
          </Title>
          <RequestButtons contractor={contractor} />
        </Group>
        <ContractorProgress
          estado={contractor.estado}
          chequeados={contractor.chequeados}
          aplicables={contractor.aplicables}
          porVencer={contractor.documentos_por_vencer}
          vencidos={contractor.documentos_vencidos}
        />
        {contractor.faltantes_ficha.length > 0 && (
          <Text size="sm" c="orange.8">
            Faltan datos de la ficha: {contractor.faltantes_ficha.join(', ')}.
          </Text>
        )}
        <SegmentedControl
          aria-label="Qué requisitos ver"
          value={view}
          onChange={(v) => {
            setView(v as QuestionnaireView)
            setTouched(new Set())
          }}
          fullWidth={!!mobile}
          orientation={mobile ? 'vertical' : 'horizontal'} // a 390 px, en fila no cabe
          data={QUESTIONNAIRE_VIEWS.map((v) => ({ value: v, label: `${QUESTIONNAIRE_VIEW_LABEL[v]} (${counts[v]})` }))}
        />
        {sections.length === 0 && (
          <Text size="sm" c="dimmed">
            {view === 'falta' ? 'No falta nada por pedir.' : 'No hay nada por revisar.'}
          </Text>
        )}
        {sections.map((s) => (
          <Stack key={s.numero} gap={0}>
            <Text fw={700} size="sm" mt="sm">
              {s.numero}. {s.titulo}{' '}
              <Text span size="xs" c="dimmed" fw={400}>
                · {labelOf(CONTRACTOR_TOPIC_LABEL, s.requisitos[0]?.tema ?? '')}
              </Text>
            </Text>
            {s.requisitos.map((r) => (
              <RequirementRow
                key={r.clave}
                contractor={contractor}
                req={r}
                onDialog={setDialog}
                onTouch={touch}
                collapsible={!!mobile}
              />
            ))}
          </Stack>
        ))}
      </Stack>
      <Modal opened={dialog !== null} onClose={() => setDialog(null)} title={title} fullScreen={mobile}>
        {dialog?.kind === 'reabrir' && <ReopenForm req={dialog.req} onDone={() => setDialog(null)} />}
        {dialog?.kind === 'quitar' && <WithdrawConfirm dialog={dialog} onDone={() => setDialog(null)} />}
        {dialog?.kind === 'retirar' && (
          <WithdrawConfirm dialog={{ kind: 'retirar', req: dialog.req }} onDone={() => setDialog(null)} />
        )}
        {dialog && dialog.kind !== 'reabrir' && dialog.kind !== 'quitar' && dialog.kind !== 'retirar' && (
          <AnswerForm
            contractor={contractor}
            dialog={{ kind: dialog.kind, req: dialog.req }}
            onDone={() => setDialog(null)}
          />
        )}
      </Modal>
    </Card>
  )
}
