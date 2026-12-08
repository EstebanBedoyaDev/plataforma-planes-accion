import {
  Alert,
  Anchor,
  Badge,
  Button,
  Checkbox,
  FileInput,
  Group,
  List,
  ScrollArea,
  Stack,
  Stepper,
  Table,
  Text,
  Title,
} from '@mantine/core'
import { useState } from 'react'
import { Link, useNavigate, useOutletContext } from 'react-router'

import { ApiError } from '../api'
import type { Me } from '../auth'
import { ErrorAlert } from '../components/ConflictDetails'
import { NoAccess } from '../components/NoAccess'
import {
  CONTRACTOR_TEMPLATE_URL,
  type ContractorImportPreview,
  useConfirmContractorImport,
  useDiscardContractorImport,
  usePreviewContractorImport,
} from '../contractors'
import { CONTRACTOR_CATEGORY_LABEL } from '../labels'

/** Importar contratistas: vista previa → confirmación (reglas-negocio §11). Nunca modifica uno existente. */
export default function ContractorImportPage() {
  const me = useOutletContext<Me>()
  const navigate = useNavigate()
  const previewMut = usePreviewContractorImport()
  const confirm = useConfirmContractorImport()
  const discard = useDiscardContractorImport()
  const [step, setStep] = useState(0)
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<ContractorImportPreview | null>(null)
  const [acceptSkipped, setAcceptSkipped] = useState(false)

  if (!me.permisos.gestionar_contratistas) return <NoAccess />

  const reset = () => {
    setStep(0)
    setFile(null)
    setPreview(null)
    setAcceptSkipped(false)
    previewMut.reset()
    confirm.reset()
    discard.reset()
  }
  const doDiscard = () => (preview ? discard.mutate(preview.lote_id, { onSettled: reset }) : reset())
  const batchClosed = confirm.error instanceof ApiError && confirm.error.status === 409

  return (
    <Stack gap="md">
      <Anchor component={Link} to="/contratistas" size="sm">
        ← Contratistas
      </Anchor>
      <Title order={1} size="h2">
        Importar contratistas desde Excel
      </Title>
      <Stepper active={step} size="sm" allowNextStepsSelect={false}>
        <Stepper.Step label="Archivo" description="Excel de contratistas">
          <Stack gap="md" maw={560}>
            <Text size="sm">
              Acepta la hoja «Contratistas» del consolidado o la{' '}
              <Anchor href={CONTRACTOR_TEMPLATE_URL} download>
                plantilla oficial
              </Anchor>
              . Solo crea contratistas nuevos: una empresa ya registrada se omite y se edita en su ficha.
            </Text>
            <FileInput
              label="Archivo Excel"
              placeholder="Selecciona un .xlsx"
              accept=".xlsx,.xlsm"
              value={file}
              onChange={setFile}
              clearable
              required
              description="Máximo 10 MB y 2.000 filas."
            />
            <ErrorAlert error={previewMut.error} title="No se pudo analizar el archivo" />
            <Group>
              <Button
                disabled={!file}
                loading={previewMut.isPending}
                onClick={() =>
                  file &&
                  previewMut.mutate(file, {
                    onSuccess: (p) => {
                      setPreview(p)
                      setStep(1)
                    },
                  })
                }
              >
                Ver vista previa
              </Button>
              <Button component="a" href={CONTRACTOR_TEMPLATE_URL} download variant="default">
                Descargar plantilla oficial
              </Button>
            </Group>
          </Stack>
        </Stepper.Step>

        <Stepper.Step label="Vista previa" description="Revisar">
          {preview && (
            <Stack gap="md">
              <Text size="sm">
                Hoja «{preview.hoja}»: <b>{preview.contratistas.length}</b> contratista(s) nuevo(s)
                {preview.omitidas.length > 0 && `, ${preview.omitidas.length} fila(s) omitida(s)`}.
              </Text>
              {preview.advertencias.length > 0 && (
                <Alert color="yellow" variant="light" title="Advertencias">
                  <List size="sm">
                    {preview.advertencias.map((a, i) => (
                      <List.Item key={i}>{a}</List.Item>
                    ))}
                  </List>
                </Alert>
              )}
              {preview.omitidas.length > 0 && (
                <Alert color="gray" variant="light" title="Filas que no se importan">
                  <List size="sm">
                    {preview.omitidas.map((o) => (
                      <List.Item key={o.fila}>
                        Fila {o.fila}: {o.motivo}
                      </List.Item>
                    ))}
                  </List>
                </Alert>
              )}
              <ScrollArea type="auto">
                <Table fz="sm" striped miw={640}>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Fila</Table.Th>
                      <Table.Th>Empresa</Table.Th>
                      <Table.Th>Categorías</Table.Th>
                      <Table.Th>Contacto</Table.Th>
                      <Table.Th>Teléfono</Table.Th>
                      <Table.Th>Finca</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {preview.contratistas.map((r) => (
                      <Table.Tr key={r.fila}>
                        <Table.Td>{r.fila}</Table.Td>
                        <Table.Td>{r.nombre}</Table.Td>
                        <Table.Td>
                          <Group gap={4}>
                            {r.categorias.map((c) => (
                              <Badge key={c} variant="outline" color="gray" size="sm">
                                {CONTRACTOR_CATEGORY_LABEL[c]}
                              </Badge>
                            ))}
                          </Group>
                        </Table.Td>
                        <Table.Td>{r.contacto ?? '—'}</Table.Td>
                        <Table.Td>{r.telefono ?? '—'}</Table.Td>
                        <Table.Td>{r.finca ?? '—'}</Table.Td>
                      </Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              </ScrollArea>
              <Group>
                <Button onClick={() => setStep(2)} disabled={preview.contratistas.length === 0}>
                  Continuar
                </Button>
                <Button variant="default" color="red" onClick={doDiscard} loading={discard.isPending}>
                  Descartar
                </Button>
              </Group>
            </Stack>
          )}
        </Stepper.Step>

        <Stepper.Step label="Confirmar" description="Crear">
          {preview && (
            <Stack gap="md" maw={560}>
              <Text size="sm">
                Se crearán {preview.contratistas.length} contratista(s) con alcance «servicio general» (editable en cada
                ficha).
              </Text>
              {preview.omitidas.length > 0 && (
                <Checkbox
                  checked={acceptSkipped}
                  onChange={(e) => setAcceptSkipped(e.currentTarget.checked)}
                  label={`Importar sin las ${preview.omitidas.length} fila(s) omitida(s)`}
                />
              )}
              <ErrorAlert error={confirm.error} title="No se pudo importar" />
              <Group>
                {batchClosed ? (
                  <Button onClick={reset}>Empezar de nuevo</Button>
                ) : (
                  <Button
                    loading={confirm.isPending}
                    disabled={!file || (preview.omitidas.length > 0 && !acceptSkipped)}
                    onClick={() =>
                      file &&
                      confirm.mutate(
                        { loteId: preview.lote_id, file, aceptaOmitidas: acceptSkipped },
                        { onSuccess: (r) => navigate('/contratistas', { state: { importados: r } }) },
                      )
                    }
                  >
                    Importar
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
