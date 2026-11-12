import {
  Alert,
  Anchor,
  Badge,
  Button,
  Card,
  Checkbox,
  FileInput,
  Group,
  List,
  Radio,
  ScrollArea,
  Select,
  SimpleGrid,
  Stack,
  Stepper,
  Table,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import { useState } from 'react'
import { Link, useNavigate, useOutletContext } from 'react-router'

import { ApiError } from '../api'
import type { Me } from '../auth'
import { ConditionBadge } from '../components/ConditionBadge'
import { ErrorAlert } from '../components/ConflictDetails'
import { NoAccess } from '../components/NoAccess'
import { useDepartments } from '../departments'
import { fieldErrors } from '../fieldErrors'
import {
  type ImportPreview,
  TEMPLATE_URL,
  useConfirmImport,
  useDiscardImport,
  usePreviewImport,
} from '../imports'
import { ACTION_STATUS_LABEL, formatDate, IMPORT_PROFILE_LABEL, labelOf, PLAN_STATUS_LABEL } from '../labels'

const NO_RESPONSIBLE = 'ninguno'

function Stat({ label, value, color }: { label: string; value: number; color?: string }) {
  return (
    <Card withBorder padding="sm">
      <Text size="xs" c="dimmed" fw={500}>
        {label}
      </Text>
      <Text fw={700} fz={22} c={color}>
        {value}
      </Text>
    </Card>
  )
}

/** Paso 1: departamento de destino y archivo. */
function UploadStep({ onPreview }: { onPreview: (p: ImportPreview, file: File) => void }) {
  const departments = useDepartments()
  const preview = usePreviewImport()
  const [department, setDepartment] = useState<string | null>(null)
  const [file, setFile] = useState<File | null>(null)
  const errors = fieldErrors(preview.error)
  const options = (departments.data ?? [])
    .filter((d) => d.activo)
    .map((d) => ({ value: String(d.id), label: `${d.codigo} · ${d.nombre}` }))

  const submit = () => {
    if (!department || !file) return
    preview.mutate({ file, departmentId: Number(department) }, { onSuccess: (p) => onPreview(p, file) })
  }

  return (
    <Stack gap="md" maw={560}>
      <Text size="sm">
        Cada archivo crea un plan nuevo en el departamento que elijas; nunca modifica un plan existente. Formatos
        aceptados: los cronogramas de RH y SSO o la{' '}
        <Anchor href={TEMPLATE_URL} download>
          plantilla oficial
        </Anchor>
        .
      </Text>
      <Select
        label="Departamento de destino"
        placeholder="Elige el departamento"
        data={options}
        value={department}
        onChange={setDepartment}
        searchable
        required
        error={errors.departamento_id}
      />
      <FileInput
        label="Archivo Excel"
        placeholder="Selecciona un .xlsx"
        accept=".xlsx,.xlsm"
        value={file}
        onChange={setFile}
        clearable
        required
        description="Máximo 10 MB y 2.000 acciones."
      />
      <ErrorAlert error={preview.error} title="No se pudo analizar el archivo" />
      <Group>
        <Button onClick={submit} loading={preview.isPending} disabled={!department || !file}>
          Ver vista previa
        </Button>
        <Button component="a" href={TEMPLATE_URL} download variant="default">
          Descargar plantilla oficial
        </Button>
      </Group>
    </Stack>
  )
}

/** Paso 2: lo que se importaría, según el análisis del servidor. */
function PreviewStep({
  preview,
  responsibles,
  setResponsible,
}: {
  preview: ImportPreview
  responsibles: Record<string, string | null>
  setResponsible: (name: string, value: string | null) => void
}) {
  const candidates = [
    { value: NO_RESPONSIBLE, label: 'Sin responsable (asignar después)' },
    ...preview.candidatos.map((c) => ({ value: String(c.id), label: c.nombre })),
  ]
  const names = new Map(preview.candidatos.map((c) => [c.id, c.nombre]))
  return (
    <Stack gap="md">
      <Group gap="xs">
        <Badge variant="light" tt="none">
          {preview.plantilla ? 'Plantilla oficial' : labelOf(IMPORT_PROFILE_LABEL, preview.perfil)}
        </Badge>
        <Text size="sm" c="dimmed">
          {preview.archivo} · {preview.departamento.codigo} · condición al {formatDate(preview.hoy_planta)} con{' '}
          {preview.dias_aviso} días de aviso
        </Text>
      </Group>
      {preview.departamento_sugerido && (
        <Text size="sm" c="dimmed">
          El archivo indica el departamento «{preview.departamento_sugerido}» (solo una sugerencia).
        </Text>
      )}

      {preview.duplicado && (
        <Alert color="orange" variant="light" title="Este archivo ya se importó">
          <Text size="sm">
            Un archivo idéntico creó el plan{' '}
            <Anchor component={Link} to={`/planes/${preview.duplicado.plan_id}`} target="_blank">
              {preview.duplicado.titulo}
            </Anchor>
            . Si lo importas otra vez se creará otro plan; tendrás que confirmarlo en el último paso.
          </Text>
        </Alert>
      )}

      <SimpleGrid cols={{ base: 3 }} maw={480}>
        <Stat label="Acciones" value={preview.resumen.total} />
        <Stat label="Vencidas" value={preview.resumen.vencidas} color={preview.resumen.vencidas ? 'red.8' : undefined} />
        <Stat label="Por vencer" value={preview.resumen.por_vencer} />
      </SimpleGrid>

      {preview.sin_resolver.length > 0 && (
        <Card withBorder>
          <Stack gap="sm">
            <Title order={2} size="h4">
              Responsables sin emparejar
            </Title>
            <Text size="sm" c="dimmed">
              Elige a qué usuario de {preview.departamento.nombre} corresponde cada nombre del Excel. El emparejamiento
              se recordará para las siguientes importaciones de este departamento.
            </Text>
            <SimpleGrid cols={{ base: 1, sm: 2 }}>
              {preview.sin_resolver.map((name) => (
                <Select
                  key={name}
                  label={`«${name}»`}
                  placeholder="Elige una opción"
                  data={candidates}
                  value={responsibles[name] ?? null}
                  onChange={(v) => setResponsible(name, v)}
                  searchable
                  required
                />
              ))}
            </SimpleGrid>
          </Stack>
        </Card>
      )}

      {preview.filas_omitidas.length > 0 && (
        <Alert color="red" variant="light" title={`${preview.filas_omitidas.length} fila(s) no se importarán`}>
          <List size="sm" spacing={2}>
            {preview.filas_omitidas.map((r) => (
              <List.Item key={r.fila}>
                Fila {r.fila}: {r.motivo}
              </List.Item>
            ))}
          </List>
        </Alert>
      )}

      {preview.advertencias.length > 0 && (
        <Alert color="yellow" variant="light" title="Advertencias">
          <List size="sm" spacing={2}>
            {preview.advertencias.map((w) => (
              <List.Item key={w}>{w}</List.Item>
            ))}
          </List>
        </Alert>
      )}

      <ScrollArea type="auto" offsetScrollbars>
        <Table striped verticalSpacing="xs" miw={900} bg="white">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>N.º</Table.Th>
              <Table.Th>Hallazgo</Table.Th>
              <Table.Th>Acción</Table.Th>
              <Table.Th>Evidencia</Table.Th>
              <Table.Th>Responsable</Table.Th>
              <Table.Th>Fecha límite</Table.Th>
              <Table.Th>Estado</Table.Th>
              <Table.Th>Condición</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {preview.filas.map((r) => (
              <Table.Tr key={r.fila}>
                <Table.Td>{r.n ?? '—'}</Table.Td>
                <Table.Td>
                  <Text size="sm" lineClamp={3}>
                    {r.hallazgo ?? '—'}
                  </Text>
                </Table.Td>
                <Table.Td>
                  <Text size="sm" lineClamp={3}>
                    {r.accion}
                  </Text>
                </Table.Td>
                <Table.Td>
                  <Text size="sm" lineClamp={3}>
                    {r.evidencia ?? '—'}
                  </Text>
                </Table.Td>
                <Table.Td>
                  {r.responsable_id ? (names.get(r.responsable_id) ?? r.responsable) : (r.responsable ?? '—')}
                </Table.Td>
                <Table.Td style={{ whiteSpace: 'nowrap' }}>{formatDate(r.fecha_limite)}</Table.Td>
                <Table.Td>{labelOf(ACTION_STATUS_LABEL, r.estado)}</Table.Td>
                <Table.Td>{r.condicion && <ConditionBadge condicion={r.condicion} dias={r.dias_restantes} />}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </ScrollArea>
    </Stack>
  )
}

export function ImportPage() {
  const me = useOutletContext<Me>()
  const navigate = useNavigate()
  const confirm = useConfirmImport()
  const discard = useDiscardImport()
  const [step, setStep] = useState(0)
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<ImportPreview | null>(null)
  const [responsibles, setResponsibles] = useState<Record<string, string | null>>({})
  const [title, setTitle] = useState('')
  const [status, setStatus] = useState<'borrador' | 'activo'>('borrador')
  const [acceptDuplicate, setAcceptDuplicate] = useState(false)
  const [acceptSkipped, setAcceptSkipped] = useState(false)

  if (!me.permisos.gestionar_planes) return <NoAccess />

  const reset = () => {
    setStep(0)
    setFile(null)
    setPreview(null)
    setResponsibles({})
    setAcceptDuplicate(false)
    setAcceptSkipped(false)
    confirm.reset()
    discard.reset()
  }

  const onPreview = (p: ImportPreview, f: File) => {
    setPreview(p)
    setFile(f)
    setTitle(p.titulo_sugerido)
    setResponsibles({})
    setStep(1)
  }

  const unresolvedPending = preview ? preview.sin_resolver.filter((n) => !responsibles[n]) : []
  // 409 al confirmar (lote ya resuelto, o un duplicado que apareció después de la vista previa): no se reintenta
  // a ciegas; se vuelve a empezar para ver la vista previa actualizada.
  const batchClosed = confirm.error instanceof ApiError && confirm.error.status === 409
  const errors = fieldErrors(confirm.error)

  const doDiscard = () => {
    if (!preview) return reset()
    discard.mutate(preview.lote_id, { onSettled: reset })
  }

  const doConfirm = () => {
    if (!preview || !file) return
    confirm.mutate(
      {
        loteId: preview.lote_id,
        file,
        decisions: {
          titulo: title,
          estado: status,
          responsables: preview.sin_resolver.map((nombre) => {
            const v = responsibles[nombre]
            return { nombre, usuario_id: v && v !== NO_RESPONSIBLE ? Number(v) : null }
          }),
          acepta_duplicado: acceptDuplicate,
          acepta_omitidas: acceptSkipped,
        },
      },
      { onSuccess: ({ plan_id }) => navigate(`/planes/${plan_id}`) },
    )
  }

  const canConfirm =
    !!title.trim() &&
    (!preview?.duplicado || acceptDuplicate) &&
    (!preview?.filas_omitidas.length || acceptSkipped) &&
    unresolvedPending.length === 0

  return (
    <Stack gap="md">
      <Title order={1} size="h2">
        Importar plan desde Excel
      </Title>
      <Stepper active={step} size="sm" allowNextStepsSelect={false}>
        <Stepper.Step label="Archivo" description="Departamento y Excel">
          <UploadStep onPreview={onPreview} />
        </Stepper.Step>

        <Stepper.Step label="Vista previa" description="Revisar y emparejar">
          {preview && (
            <Stack gap="md">
              <PreviewStep
                preview={preview}
                responsibles={responsibles}
                setResponsible={(name, v) => setResponsibles((prev) => ({ ...prev, [name]: v }))}
              />
              {unresolvedPending.length > 0 && (
                <Text size="sm" c="dimmed">
                  Falta emparejar {unresolvedPending.length} nombre(s) para continuar.
                </Text>
              )}
              <Group>
                <Button onClick={() => setStep(2)} disabled={unresolvedPending.length > 0}>
                  Continuar
                </Button>
                <Button variant="default" color="red" onClick={doDiscard} loading={discard.isPending}>
                  Descartar
                </Button>
              </Group>
            </Stack>
          )}
        </Stepper.Step>

        <Stepper.Step label="Confirmar" description="Título y estado">
          {preview && (
            <Stack gap="md" maw={560}>
              <TextInput
                label="Título del plan"
                value={title}
                onChange={(e) => setTitle(e.currentTarget.value)}
                maxLength={255}
                required
                error={errors['decisiones.titulo']}
              />
              <Radio.Group
                label="Estado inicial"
                value={status}
                onChange={(v) => setStatus(v === 'activo' ? 'activo' : 'borrador')}
                description="En borrador puedes revisarlo antes de que cuente en los indicadores del departamento."
              >
                <Group mt="xs">
                  <Radio value="borrador" label={PLAN_STATUS_LABEL.borrador} />
                  <Radio value="activo" label={PLAN_STATUS_LABEL.activo} />
                </Group>
              </Radio.Group>
              <Text size="sm">
                Se crearán {preview.resumen.total} acciones en {preview.departamento.nombre}, con el estado que traen del
                Excel.
              </Text>
              {preview.duplicado && (
                <Checkbox
                  checked={acceptDuplicate}
                  onChange={(e) => setAcceptDuplicate(e.currentTarget.checked)}
                  label={`Sé que este archivo ya se importó en «${preview.duplicado.titulo}» y quiero crear otro plan`}
                />
              )}
              {preview.filas_omitidas.length > 0 && (
                <Checkbox
                  checked={acceptSkipped}
                  onChange={(e) => setAcceptSkipped(e.currentTarget.checked)}
                  label={`Importar sin las ${preview.filas_omitidas.length} fila(s) que no se pueden importar`}
                />
              )}
              <ErrorAlert error={confirm.error} title="No se pudo importar" />
              <Group>
                {batchClosed ? (
                  <Button onClick={reset}>Empezar de nuevo</Button>
                ) : (
                  <Button onClick={doConfirm} loading={confirm.isPending} disabled={!canConfirm}>
                    Importar y abrir el plan
                  </Button>
                )}
                <Button variant="default" onClick={() => setStep(1)} disabled={confirm.isPending}>
                  Volver
                </Button>
                <Button variant="default" color="red" onClick={doDiscard} loading={discard.isPending}>
                  Descartar
                </Button>
              </Group>
            </Stack>
          )}
        </Stepper.Step>
      </Stepper>
    </Stack>
  )
}
