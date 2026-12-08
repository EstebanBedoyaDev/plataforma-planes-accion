import {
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
  Tabs,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { IconSearch } from '@tabler/icons-react'
import { useState } from 'react'
import { Link, useNavigate, useOutletContext, useSearchParams } from 'react-router'

import type { Me } from '../auth'
import { ErrorAlert } from '../components/ConflictDetails'
import { ContractorForm } from '../components/ContractorForm'
import { NoAccess } from '../components/NoAccess'
import { CATEGORIES, type CategoryTab, countByCategory, filterContractors, useContractors } from '../contractors'
import { CONTRACTOR_CATEGORY_LABEL } from '../labels'

/** Lista de contratistas por categoría, con búsqueda (reglas-negocio §11). */
export default function ContractorsPage() {
  const me = useOutletContext<Me>()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const [includeInactive, setIncludeInactive] = useState(false)
  const [creating, setCreating] = useState(false)
  const mobile = useMediaQuery('(max-width: 48em)')
  const list = useContractors(includeInactive, me.permisos.ver_contratistas)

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
