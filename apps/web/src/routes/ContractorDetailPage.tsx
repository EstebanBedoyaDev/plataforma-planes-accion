import {
  Anchor,
  Badge,
  Button,
  Card,
  FileInput,
  Group,
  Loader,
  Modal,
  SimpleGrid,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { type FormEvent, type ReactNode, useState } from 'react'
import { Link, useOutletContext, useParams } from 'react-router'

import { downloadFile } from '../api'
import type { Me } from '../auth'
import { ErrorAlert } from '../components/ConflictDetails'
import { DownloadButton } from '../components/DownloadButton'
import { ContractorForm } from '../components/ContractorForm'
import { ContractorQuestionnaire } from '../components/ContractorQuestionnaire'
import { NoAccess } from '../components/NoAccess'
import {
  type Contract,
  type Contractor,
  contractFilePath,
  useContractor,
  useSetContractorActive,
  useUploadContract,
  dossierPath,
} from '../contractors'
import { fieldErrors } from '../fieldErrors'
import {
  CONTRACTOR_CATEGORY_LABEL,
  CONTRACTOR_RISK_LABEL,
  CONTRACTOR_SCOPE_LABEL,
  formatDate,
  formatSize,
  labelOf,
} from '../labels'

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <Stack gap={0}>
      <Text size="xs" c="dimmed">
        {label}
      </Text>
      <Text size="sm">{children ?? '—'}</Text>
    </Stack>
  )
}

function ContractUpload({ contractor, onDone }: { contractor: Contractor; onDone: () => void }) {
  const upload = useUploadContract()
  const [numero, setNumero] = useState('')
  const [inicio, setInicio] = useState('')
  const [fin, setFin] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const errors = fieldErrors(upload.error)

  function onSubmit(e: FormEvent) {
    e.preventDefault()
    if (!file) return
    upload.mutate({ id: contractor.id, file, numero, inicio, fin }, { onSuccess: onDone })
  }

  return (
    <form onSubmit={onSubmit} noValidate>
      <Stack gap="sm">
        <ErrorAlert error={upload.error} title="No se pudo subir el contrato" />
        <TextInput
          label="Número de contrato"
          required
          maxLength={60}
          value={numero}
          error={errors.numero}
          onChange={(e) => setNumero(e.currentTarget.value)}
        />
        <SimpleGrid cols={2} spacing="sm">
          <TextInput
            type="date"
            label="Vigente desde"
            required
            value={inicio}
            error={errors.inicio}
            onChange={(e) => setInicio(e.currentTarget.value)}
          />
          <TextInput
            type="date"
            label="Vigente hasta"
            required
            value={fin}
            min={inicio || undefined}
            error={errors.fin}
            onChange={(e) => setFin(e.currentTarget.value)}
          />
        </SimpleGrid>
        <FileInput
          label="Contrato firmado (PDF)"
          placeholder="Selecciona el PDF"
          accept="application/pdf,.pdf"
          required
          value={file}
          onChange={setFile}
          clearable
          error={errors.archivo}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={onDone}>
            Cancelar
          </Button>
          <Button type="submit" loading={upload.isPending} disabled={!numero.trim() || !inicio || !fin || !file}>
            Subir contrato
          </Button>
        </Group>
      </Stack>
    </form>
  )
}

function ContractsCard({ contractor }: { contractor: Contractor }) {
  const [uploading, setUploading] = useState(false)
  const [downloadError, setDownloadError] = useState<unknown>(null)
  const mobile = useMediaQuery('(max-width: 48em)')
  const [current, ...history] = contractor.contratos
  const download = (c: Contract) => {
    setDownloadError(null)
    downloadFile(contractFilePath(c.id), 'contrato.pdf').catch(setDownloadError)
  }
  const validity = (c: Contract) => (
    <>
      {formatDate(c.inicio)} – {formatDate(c.fin)}{' '}
      {c.vencido && (
        <Badge color="red" variant="light" size="sm">
          Vencido
        </Badge>
      )}
    </>
  )

  return (
    <Card withBorder padding="md" radius="md">
      <Stack gap="sm">
        <Group justify="space-between">
          <Title order={2} size="h4">
            Contrato
          </Title>
          {contractor.contrato_subible && (
            <Button size="xs" variant="light" onClick={() => setUploading(true)}>
              {current ? 'Subir contrato nuevo' : 'Subir contrato'}
            </Button>
          )}
        </Group>
        <ErrorAlert error={downloadError} title="No se pudo descargar el contrato" />
        {!current ? (
          <Text size="sm" c="dimmed">
            Sin contrato registrado.
          </Text>
        ) : (
          <SimpleGrid cols={{ base: 1, sm: 3 }} spacing="sm">
            <Field label="Número">{current.numero}</Field>
            <Field label="Vigencia">{validity(current)}</Field>
            <Field label="Archivo">
              <Anchor component="button" type="button" size="sm" onClick={() => download(current)}>
                {current.archivo}
              </Anchor>{' '}
              ({formatSize(current.tamano)})
            </Field>
          </SimpleGrid>
        )}
        {history.length > 0 && (
          <Table.ScrollContainer minWidth={420}>
            <Table fz="sm" verticalSpacing={4}>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Anteriores</Table.Th>
                  <Table.Th>Vigencia</Table.Th>
                  <Table.Th />
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {history.map((c) => (
                  <Table.Tr key={c.id}>
                    <Table.Td>{c.numero}</Table.Td>
                    <Table.Td>{validity(c)}</Table.Td>
                    <Table.Td>
                      <Anchor component="button" type="button" size="sm" onClick={() => download(c)}>
                        Descargar
                      </Anchor>
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        )}
      </Stack>
      <Modal opened={uploading} onClose={() => setUploading(false)} title="Subir contrato" fullScreen={mobile}>
        {uploading && <ContractUpload contractor={contractor} onDone={() => setUploading(false)} />}
      </Modal>
    </Card>
  )
}

/** Ficha del contratista con su contrato y el cuestionario (reglas-negocio §11). */
export default function ContractorDetailPage() {
  const me = useOutletContext<Me>()
  const id = Number(useParams().id)
  const query = useContractor(me.permisos.ver_contratistas ? id : NaN)
  const setActive = useSetContractorActive()
  const [editing, setEditing] = useState(false)
  const mobile = useMediaQuery('(max-width: 48em)')

  if (!me.permisos.ver_contratistas) return <NoAccess />
  if (query.isLoading) return <Loader aria-label="Cargando" />
  if (!query.data) return <ErrorAlert error={query.error} />
  const c = query.data

  return (
    <Stack gap="md">
      <Anchor component={Link} to="/contratistas" size="sm">
        ← Contratistas
      </Anchor>
      <Group justify="space-between" align="flex-start">
        <Stack gap={4} style={{ minWidth: 0 }}>
          <Title order={1} size="h2">
            {c.nombre}
          </Title>
          <Group gap={4}>
            {c.categorias.map((cat) => (
              <Badge key={cat} variant="outline" color="gray">
                {CONTRACTOR_CATEGORY_LABEL[cat]}
              </Badge>
            ))}
            {!c.activo && (
              <Badge color="gray" variant="light">
                Inactivo
              </Badge>
            )}
          </Group>
        </Stack>
        {(c.editable || c.expediente_descargable) && (
          <Group gap="xs" align="flex-start">
            {c.expediente_descargable && (
              <DownloadButton
                path={dossierPath(c.id)}
                fallbackName="expediente.zip"
                label="Descargar expediente"
                errorTitle="No se pudo descargar el expediente"
                variant="default"
                size="sm"
              />
            )}
            {c.editable && c.activo && (
              <Button size="sm" onClick={() => setEditing(true)}>
                Editar ficha
              </Button>
            )}
            {c.editable && (
              <Button
                size="sm"
                variant="default"
                color={c.activo ? 'red' : undefined}
                loading={setActive.isPending}
                onClick={() => setActive.mutate({ id: c.id, activo: !c.activo })}
              >
                {c.activo ? 'Desactivar' : 'Reactivar'}
              </Button>
            )}
          </Group>
        )}
      </Group>
      <ErrorAlert error={setActive.error} />

      <Card withBorder padding="md" radius="md">
        <Stack gap="sm">
          <Title order={2} size="h4">
            Ficha
          </Title>
          <SimpleGrid cols={{ base: 1, xs: 2, md: 3 }} spacing="sm">
            <Field label="Contacto">{c.contacto}</Field>
            <Field label="Teléfono">{c.telefono}</Field>
            <Field label="Correo">{c.correo}</Field>
            <Field label="Servicio">{c.servicio}</Field>
            <Field label="Finca">{c.finca}</Field>
            <Field label="Área usuaria">{c.area_usuaria}</Field>
          </SimpleGrid>
          <Text size="sm" fw={600} mt="xs">
            Datos generales
          </Text>
          <SimpleGrid cols={{ base: 1, xs: 2, md: 3 }} spacing="sm">
            <Field label="Razón social">{c.razon_social}</Field>
            <Field label="NIT">{c.nit}</Field>
            <Field label="Representante legal">{c.representante_legal}</Field>
            <Field label="Trabajadores asignados">{c.trabajadores_asignados}</Field>
            <Field label="Trabajadores totales">{c.trabajadores_totales}</Field>
            <Field label="Alcance">{c.alcance && labelOf(CONTRACTOR_SCOPE_LABEL, c.alcance)}</Field>
            <Field label="Nivel de riesgo">{c.riesgo && labelOf(CONTRACTOR_RISK_LABEL, c.riesgo)}</Field>
            <Field label="Subcontratistas">
              {c.usa_subcontratistas == null ? null : c.usa_subcontratistas ? c.subcontratistas || 'Sí' : 'No'}
            </Field>
          </SimpleGrid>
        </Stack>
      </Card>

      {c.contratos_visibles && <ContractsCard contractor={c} />}

      <ContractorQuestionnaire contractor={c} reviews={me.permisos.temas_revision.length > 0} />

      <Modal opened={editing} onClose={() => setEditing(false)} title="Editar ficha" size="lg" fullScreen={mobile}>
        {editing && <ContractorForm contractor={c} onClose={() => setEditing(false)} />}
      </Modal>
    </Stack>
  )
}
