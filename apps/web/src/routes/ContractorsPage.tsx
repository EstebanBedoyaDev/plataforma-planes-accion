import {
  Alert,
  Anchor,
  Badge,
  Button,
  Card,
  Group,
  Loader,
  Modal,
  SimpleGrid,
  Stack,
  Switch,
  Table,
  Tabs,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { IconSearch } from '@tabler/icons-react'
import { useState } from 'react'
import { Link, useLocation, useNavigate, useOutletContext, useSearchParams } from 'react-router'

import type { Me } from '../auth'
import { ErrorAlert } from '../components/ConflictDetails'
import { DownloadButton } from '../components/DownloadButton'
import { ContractorForm } from '../components/ContractorForm'
import { ContractorProgress } from '../components/ContractorQuestionnaire'
import { NoAccess } from '../components/NoAccess'
import {
  CATEGORIES,
  type CategoryTab,
  countByCategory,
  filterContractors,
  useContractors,
  importNotice,
  summaryCards,
  commitmentsText,
  useContractorSummary,
  EXPORT_PATH,
} from '../contractors'
import { CONTRACTOR_CATEGORY_LABEL, CONTRACTOR_TOPIC_LABEL } from '../labels'

/** Resumen (§11.6): por categoría y por revisar por tema. En el celular, una tarjeta por categoría (la tabla no
 * cabe a 390 px). */
function SummaryCard({ enabled, mobile }: { enabled: boolean; mobile: boolean }) {
  const summary = useContractorSummary(enabled)
  if (!summary.data) return <ErrorAlert error={summary.error} />
  const rows = summaryCards(summary.data.categorias)
  const pending = summary.data.temas.filter((t) => t.por_revisar > 0)
  return (
    <Card withBorder padding="md" radius="md">
      <Stack gap="xs">
        <Title order={2} size="h4">
          Resumen
        </Title>
        {rows.length > 0 && mobile && (
          <Stack gap="xs" aria-label="Resumen por categoría">
            {rows.map((r) => (
              <Card
                key={r.categoria}
                withBorder
                padding="xs"
                radius="sm"
                aria-label={CONTRACTOR_CATEGORY_LABEL[r.categoria]}
              >
                <Text size="sm" fw={600}>
                  {CONTRACTOR_CATEGORY_LABEL[r.categoria]}
                </Text>
                <SimpleGrid cols={3} spacing={4}>
                  {(
                    [
                      ['Completos', r.completos],
                      ['Con compromisos', r.con_compromisos],
                      ['Pendientes', r.pendientes],
                    ] as const
                  ).map(([label, n]) => (
                    <Stack key={label} gap={0}>
                      <Text size="lg" fw={700}>
                        {n}
                      </Text>
                      <Text size="xs" c="dimmed">
                        {label}
                      </Text>
                    </Stack>
                  ))}
                </SimpleGrid>
              </Card>
            ))}
          </Stack>
        )}
        {rows.length > 0 && !mobile && (
          <Table.ScrollContainer minWidth={420}>
            <Table fz="sm" verticalSpacing={4}>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Categoría</Table.Th>
                  <Table.Th ta="right">Completos</Table.Th>
                  <Table.Th ta="right">Con compromisos</Table.Th>
                  <Table.Th ta="right">Pendientes</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {rows.map((r) => (
                  <Table.Tr key={r.categoria}>
                    <Table.Td>{CONTRACTOR_CATEGORY_LABEL[r.categoria]}</Table.Td>
                    <Table.Td ta="right">{r.completos}</Table.Td>
                    <Table.Td ta="right">{r.con_compromisos}</Table.Td>
                    <Table.Td ta="right">{r.pendientes}</Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        )}
        <Text size="xs" c="dimmed">
          Solo contratistas activos. Un contratista en dos categorías cuenta en las dos.
        </Text>
        <Text size="sm">
          Por revisar:{' '}
          {pending.length
            ? pending.map((t) => `${CONTRACTOR_TOPIC_LABEL[t.tema]} ${t.por_revisar}`).join(' · ')
            : 'nada pendiente'}
        </Text>
        <Group gap="xs">
          <Text size="sm">Compromisos: {commitmentsText(summary.data.compromisos)}</Text>
          {summary.data.compromisos.plan_id && (
            <Anchor component={Link} to={`/planes/${summary.data.compromisos.plan_id}`} size="sm">
              Ver el plan de compromisos
            </Anchor>
          )}
        </Group>
      </Stack>
    </Card>
  )
}

/** Lista de contratistas por categoría, con búsqueda (reglas-negocio §11). */
export default function ContractorsPage() {
  const me = useOutletContext<Me>()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const [includeInactive, setIncludeInactive] = useState(false)
  const [creating, setCreating] = useState(false)
  const mobile = useMediaQuery('(max-width: 48em)')
  const list = useContractors(includeInactive, me.permisos.ver_contratistas)
  const location = useLocation()
  const notice = importNotice(location.state)

  if (!me.permisos.ver_contratistas) return <NoAccess />

  const tab = (params.get('categoria') as CategoryTab | null) ?? 'todas'
  const query = params.get('q') ?? ''
  const setParam = (key: string, value: string) => {
    const next = new URLSearchParams(params)
    if (value && value !== 'todas') next.set(key, value)
    else next.delete(key)
    setParams(next, { replace: true })
  }
  const items = list.data ?? []
  const counts = countByCategory(items)
  const shown = filterContractors(items, tab, query)

  return (
    <Stack gap="md">
      <Group justify="space-between" align="flex-end">
        <Title order={1} size="h2">
          Contratistas
        </Title>
        <Group gap="xs">
          {me.permisos.temas_revision.length > 0 && (
            <Button component={Link} to="/contratistas/revisar" size="sm">
              Por revisar
            </Button>
          )}
          {me.permisos.exportar_contratistas && (
            <DownloadButton
              path={EXPORT_PATH}
              fallbackName="contratistas.xlsx"
              label="Exportar Excel"
              errorTitle="No se pudo exportar"
              variant="default"
              size="sm"
            />
          )}
          {me.permisos.gestionar_revisores && (
            <Button component={Link} to="/contratistas/revisores" variant="default" size="sm">
              Revisores por tema
            </Button>
          )}
          {me.permisos.gestionar_contratistas && (
            <>
              <Button component={Link} to="/contratistas/importar" variant="default" size="sm">
                Importar
              </Button>
              <Button size="sm" onClick={() => setCreating(true)}>
                Nuevo contratista
              </Button>
            </>
          )}
        </Group>
      </Group>

      {notice && (
        <Alert
          color="green"
          withCloseButton
          closeButtonLabel="Cerrar aviso"
          onClose={() => navigate(`${location.pathname}${location.search}`, { replace: true, state: null })}
        >
          {notice}
        </Alert>
      )}

      <SummaryCard enabled={me.permisos.ver_contratistas} mobile={!!mobile} />

      <Group gap="sm" align="flex-end">
        <TextInput
          aria-label="Buscar contratista"
          placeholder="Buscar por empresa, contacto, servicio o finca"
          leftSection={<IconSearch size={16} />}
          value={query}
          onChange={(e) => setParam('q', e.currentTarget.value)}
          style={{ flex: 1, minWidth: 220 }}
        />
        <Switch
          label="Ver inactivos"
          checked={includeInactive}
          onChange={(e) => setIncludeInactive(e.currentTarget.checked)}
        />
      </Group>

      <Tabs value={tab} onChange={(v) => setParam('categoria', v ?? 'todas')} keepMounted={false}>
        <Tabs.List style={{ flexWrap: 'wrap' }}>
          <Tabs.Tab value="todas">Todas ({items.length})</Tabs.Tab>
          {CATEGORIES.map((c) => (
            <Tabs.Tab key={c} value={c}>
              {CONTRACTOR_CATEGORY_LABEL[c]} ({counts[c]})
            </Tabs.Tab>
          ))}
        </Tabs.List>
      </Tabs>

      {list.isLoading && <Loader aria-label="Cargando" />}
      <ErrorAlert error={list.error} />
      {list.isSuccess && shown.length === 0 && (
        <Text c="dimmed" size="sm">
          {items.length === 0 ? 'Aún no hay contratistas registrados.' : 'Ningún contratista coincide con la búsqueda.'}
        </Text>
      )}

      <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }} spacing="sm">
        {shown.map((c) => (
          <Card key={c.id} withBorder padding="md" radius="md">
            <Stack gap={6}>
              <Group justify="space-between" wrap="nowrap" align="flex-start">
                <Anchor component={Link} to={`/contratistas/${c.id}`} fw={600} style={{ minWidth: 0 }}>
                  {c.nombre}
                </Anchor>
                {!c.activo && (
                  <Badge color="gray" variant="light">
                    Inactivo
                  </Badge>
                )}
              </Group>
              <Group gap={4}>
                {c.categorias.map((cat) => (
                  <Badge key={cat} variant="outline" color="gray" size="sm">
                    {CONTRACTOR_CATEGORY_LABEL[cat]}
                  </Badge>
                ))}
              </Group>
              {(c.servicio || c.finca) && (
                <Text size="sm" c="dimmed">
                  {[c.servicio, c.finca].filter(Boolean).join(' · ')}
                </Text>
              )}
              {(c.contacto || c.telefono) && (
                <Text size="sm">{[c.contacto, c.telefono].filter(Boolean).join(' · ')}</Text>
              )}
              <ContractorProgress
                estado={c.estado}
                chequeados={c.chequeados}
                aplicables={c.aplicables}
                porVencer={c.documentos_por_vencer}
                vencidos={c.documentos_vencidos}
              />
            </Stack>
          </Card>
        ))}
      </SimpleGrid>

      <Modal
        opened={creating}
        onClose={() => setCreating(false)}
        title="Nuevo contratista"
        size="lg"
        fullScreen={mobile}
      >
        {creating && (
          <ContractorForm
            contractor={null}
            onClose={() => setCreating(false)}
            onSaved={(c) => navigate(`/contratistas/${c.id}`)}
          />
        )}
      </Modal>
    </Stack>
  )
}
