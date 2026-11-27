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
  NumberInput,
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
import { type PriorityDays, previewPriorityDates, validDays } from '../importDates'
import {
  ACTION_STATUS_LABEL,
  formatDate,
  IMPORT_PROFILE_LABEL,
  labelOf,
  PLAN_STATUS_LABEL,
  PRIORITY_LABEL,
} from '../labels'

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
/** Fecha de finalización (obligatoria) y, si hay filas sin fecha, los días por prioridad (§9, fase 8). */
function PlanDatesCard({
  preview,
  endDate,
  setEndDate,
  days,
  setDays,
}: {
  preview: ImportPreview
  endDate: string
  setEndDate: (v: string) => void
  days: PriorityDays
  setDays: (d: PriorityDays) => void
}) {
  const dates =
    endDate && validDays(days)
      ? previewPriorityDates(preview.filas, { hoy: preview.hoy_planta, fin: endDate, dias: days })
      : null
  const missing = preview.filas_sin_fecha
  return (
    <Card withBorder>
      <Stack gap="sm">
        <Title order={2} size="h4">
          Fechas del plan
        </Title>
        <TextInput
          type="date"
          label="Fecha de finalización del plan"
          description={
            preview.fecha_limite_mas_lejana
              ? `La fecha límite más lejana del archivo es el ${formatDate(preview.fecha_limite_mas_lejana)}.`
              : 'Meta del plan: el tablero cuenta los días que faltan hasta esta fecha.'
          }
          required
          maw={280}
          value={endDate}
          onChange={(e) => setEndDate(e.currentTarget.value)}
        />
        {endDate && endDate < preview.hoy_planta && (
          <Alert color="red" variant="light" p="xs">
            <Text size="sm">
              La fecha de finalización ya pasó (hoy es {formatDate(preview.hoy_planta)}): las acciones sin fecha
              quedarían vencidas desde el primer día.
            </Text>
          </Alert>
        )}
        {missing > 0 && (
          <>
            <Text size="sm">
              <b>{missing}</b> {missing === 1 ? 'acción no trae' : 'acciones no traen'} fecha límite. Recibirán{' '}
              <b>hoy ({formatDate(preview.hoy_planta)}) + los días de su prioridad</b>, nunca después de la fecha de
              finalización.
            </Text>
            <SimpleGrid cols={{ base: 1, xs: 3 }} maw={480}>
              {(['alta', 'media', 'baja'] as const).map((k) => (
                <NumberInput
                  key={k}
                  label={`${PRIORITY_LABEL[k]} (${preview.por_prioridad_sin_fecha[k] ?? 0})`}
                  suffix=" días"
                  min={1}
                  max={365}
                  allowDecimal={false}
                  value={days[k]}
                  error={Number.isInteger(days[k]) && days[k] >= 1 && days[k] <= 365 ? undefined : 'Entre 1 y 365'}
                  onChange={(v) => setDays({ ...days, [k]: typeof v === 'number' ? v : 0 })}
                />
              ))}
            </SimpleGrid>
          </>
        )}
        {dates && (missing > 0 || dates.propiasDespues > 0) && (
          <Text size="sm" c="dimmed">
            {missing > 0 &&
              `${dates.calculadas} recibirán fecha; ${dates.ajustadas} ` +
                `${dates.ajustadas === 1 ? 'queda' : 'quedan'} en la fecha de finalización por pasar de ella. `}
            {dates.propiasDespues > 0 &&
              `${dates.propiasDespues} ${dates.propiasDespues === 1 ? 'trae' : 'traen'} una fecha límite ` +
                'posterior a la finalización (se conserva).'}
          </Text>
        )}
      </Stack>
    </Card>
  )
}

function PreviewStep({
  preview,
  responsibles,
  setResponsible,
  computedDates,
}: {
  preview: ImportPreview
  responsibles: Record<string, string | null>
  setResponsible: (name: string, value: string | null) => void
  /** Fechas calculadas por prioridad (solo para mostrar; el servidor las vuelve a calcular). */
  computedDates: Map<number, string> | null
}) {
  const infra = preview.perfil === 'infraestructura'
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
              {infra ? (
                <>
                  <Table.Th>Distrito</Table.Th>
                  <Table.Th>Finca</Table.Th>
                  <Table.Th>Categoría</Table.Th>
                  <Table.Th>Prioridad</Table.Th>
                </>
              ) : (
                <Table.Th>Hallazgo</Table.Th>
              )}
              <Table.Th>Acción</Table.Th>
              {!infra && <Table.Th>Evidencia</Table.Th>}
              <Table.Th>{infra ? 'Responsable (área)' : 'Responsable'}</Table.Th>
              <Table.Th>Fecha límite</Table.Th>
              <Table.Th>Estado</Table.Th>
              <Table.Th>Condición</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {preview.filas.map((r) => (
              <Table.Tr key={r.fila}>
                <Table.Td>{r.n ?? '—'}</Table.Td>
                {infra ? (
                  <>
                    <Table.Td>{r.distrito ?? '—'}</Table.Td>
                    <Table.Td>{r.finca ?? '—'}</Table.Td>
                    <Table.Td>{r.categoria ?? '—'}</Table.Td>
                    <Table.Td>{labelOf(PRIORITY_LABEL, r.prioridad)}</Table.Td>
                  </>
                ) : (
                  <Table.Td>
                    <Text size="sm" lineClamp={3}>
                      {r.hallazgo ?? '—'}
                    </Text>
                  </Table.Td>
                )}
                <Table.Td>
                  <Text size="sm" lineClamp={3}>
                    {r.accion}
                  </Text>
                </Table.Td>
                {!infra && (
                  <Table.Td>
                    <Text size="sm" lineClamp={3}>
                      {r.evidencia ?? '—'}
                    </Text>
                  </Table.Td>
                )}
                <Table.Td>
                  {r.responsable_id ? (names.get(r.responsable_id) ?? r.responsable) : (r.responsable ?? '—')}
                </Table.Td>
                <Table.Td style={{ whiteSpace: 'nowrap' }}>
                  {r.sin_fecha ? (
                    <Text size="sm" c="dimmed" fs="italic">
                      {computedDates?.has(r.fila)
                        ? `${formatDate(computedDates.get(r.fila) ?? null)} (calculada)`
                        : 'Por calcular'}
                    </Text>
                  ) : (
                    formatDate(r.fecha_limite)
                  )}
                </Table.Td>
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
  const [endDate, setEndDate] = useState('')
  const [days, setDays] = useState<PriorityDays>({ alta: 30, media: 60, baja: 90 })

  if (!me.permisos.gestionar_planes) return <NoAccess />

  const reset = () => {
    setStep(0)
    setFile(null)
    setPreview(null)
    setResponsibles({})
    setAcceptDuplicate(false)
    setAcceptSkipped(false)
    setEndDate('')
    confirm.reset()
    discard.reset()
  }

  const onPreview = (p: ImportPreview, f: File) => {
    setPreview(p)
    setFile(f)
    setTitle(p.titulo_sugerido)
    setResponsibles({})
    setEndDate('')
    setDays(p.dias_prioridad_por_defecto)
    setStep(1)
  }

  const unresolvedPending = preview ? preview.sin_resolver.filter((n) => !responsibles[n]) : []
  const needsDays = (preview?.filas_sin_fecha ?? 0) > 0
  const datesDecided = !!endDate && (!needsDays || validDays(days))
  const computedDates =
    preview && endDate && needsDays && validDays(days)
      ? previewPriorityDates(preview.filas, { hoy: preview.hoy_planta, fin: endDate, dias: days }).fechas
      : null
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
          fecha_fin: endDate,
          dias_prioridad: needsDays ? days : null,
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
    unresolvedPending.length === 0 &&
    datesDecided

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
              <PlanDatesCard
                preview={preview}
                endDate={endDate}
                setEndDate={setEndDate}
                days={days}
                setDays={setDays}
              />
              <PreviewStep
                preview={preview}
                responsibles={responsibles}
                setResponsible={(name, v) => setResponsibles((prev) => ({ ...prev, [name]: v }))}
                computedDates={computedDates}
              />
              {unresolvedPending.length > 0 && (
                <Text size="sm" c="dimmed">
                  Falta emparejar {unresolvedPending.length} nombre(s) para continuar.
                </Text>
              )}
              {!datesDecided && (
                <Text size="sm" c="dimmed">
                  Indica la fecha de finalización del plan{needsDays ? ' y los días por prioridad' : ''} para continuar.
                </Text>
              )}
              <Group>
                <Button onClick={() => setStep(2)} disabled={unresolvedPending.length > 0 || !datesDecided}>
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
                Excel. El plan finaliza el {formatDate(endDate || null)}
                {needsDays ? `; las ${preview.filas_sin_fecha} acciones sin fecha la reciben según su prioridad` : ''}.
              </Text>
              {errors['decisiones.fecha_fin'] && (
                <Text size="sm" c="red">
                  {errors['decisiones.fecha_fin']}
                </Text>
              )}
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
