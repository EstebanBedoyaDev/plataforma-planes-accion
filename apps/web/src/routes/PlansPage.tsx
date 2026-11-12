import { Anchor, Badge, Button, Card, Group, Loader, Modal, Select, SimpleGrid, Stack, Table, Text, Title } from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { useMemo, useState } from 'react'
import { Link, useNavigate, useOutletContext, useSearchParams } from 'react-router'

import type { Me } from '../auth'
import { ErrorAlert } from '../components/ConflictDetails'
import { NoAccess } from '../components/NoAccess'
import { PlanForm } from '../components/PlanForm'
import { formatDate, formatPct, labelOf, PLAN_STATUS_COLOR, PLAN_STATUS_LABEL } from '../labels'
import { type Plan, type PlanStatus, usePlans } from '../plans'

const STATUS_OPTIONS = (['borrador', 'activo', 'cerrado'] as const).map((s) => ({
  value: s,
  label: PLAN_STATUS_LABEL[s],
}))

export function PlanStatusBadge({ estado }: { estado: string }) {
  return (
    <Badge color={PLAN_STATUS_COLOR[estado] ?? 'gray'} variant="light">
      {labelOf(PLAN_STATUS_LABEL, estado)}
    </Badge>
  )
}

/** Cumplimiento a la fecha del plan; sin base, un texto en lugar de 0 %. */
function Compliance({ plan }: { plan: Plan }) {
  const value = plan.indicadores.cumplimiento_a_la_fecha
  if (value === null) {
    return (
      <Text size="sm" c="dimmed">
        Sin exigibles
      </Text>
    )
  }
  return <Text size="sm">{formatPct(value)}</Text>
}

function Overdue({ plan }: { plan: Plan }) {
  const n = plan.indicadores.vencidas
  return (
    <Text size="sm" c={n ? 'red.8' : undefined} fw={n ? 700 : undefined}>
      {n}
    </Text>
  )
}

export function PlansPage() {
  const me = useOutletContext<Me>()
  const navigate = useNavigate()
  const fullScreen = useMediaQuery('(max-width: 36em)')
  // El departamento va en la URL (?departamento=ID) para poder enlazarlo desde Indicadores
  const [params, setParams] = useSearchParams()
  const department = params.get('departamento')
  const setDepartment = (value: string | null) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev)
        if (value) next.set('departamento', value)
        else next.delete('departamento')
        return next
      },
      { replace: true },
    )
  const [status, setStatus] = useState<string | null>(null)
  const [creating, setCreating] = useState(false)
  const all = usePlans({})
  const list = usePlans({
    departamento_id: department ? Number(department) : undefined,
    estado: (status as PlanStatus | null) ?? undefined,
  })

  // Opciones del filtro: los departamentos de los planes visibles (incluye inactivos con planes)
  const departmentOptions = useMemo(() => {
    const seen = new Map<number, string>()
    for (const p of all.data ?? []) seen.set(p.departamento.id, `${p.departamento.codigo} · ${p.departamento.nombre}`)
    return [...seen].map(([id, label]) => ({ value: String(id), label })).sort((a, b) => a.label.localeCompare(b.label))
  }, [all.data])

  if (!me.permisos.ver_planes) return <NoAccess />

  const link = (p: Plan) => (
    <Anchor component={Link} to={`/planes/${p.id}`} fw={700}>
      {p.titulo}
    </Anchor>
  )

  return (
    <Stack gap="md">
      <Group justify="space-between">
        <Title order={1} size="h2">
          Planes
        </Title>
        {me.permisos.gestionar_planes && <Button onClick={() => setCreating(true)}>Nuevo plan</Button>}
      </Group>

      <SimpleGrid cols={{ base: 1, xs: 2 }} maw={560}>
        <Select
          label="Departamento"
          placeholder="Todos"
          clearable
          data={departmentOptions}
          value={department}
          onChange={setDepartment}
        />
        <Select label="Estado" placeholder="Todos" clearable data={STATUS_OPTIONS} value={status} onChange={setStatus} />
      </SimpleGrid>

      {list.isPending && <Loader aria-label="Cargando" />}
      {list.isError && <ErrorAlert error={list.error} />}
      {list.data && list.data.length === 0 && (
        <Text c="dimmed">{department || status ? 'Ningún plan coincide con los filtros.' : 'Aún no hay planes.'}</Text>
      )}

      {list.data && list.data.length > 0 && (
        <>
          <Table visibleFrom="sm" striped highlightOnHover verticalSpacing="sm" bg="white">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Plan</Table.Th>
                <Table.Th>Departamento</Table.Th>
                <Table.Th>Inicio</Table.Th>
                <Table.Th>Estado</Table.Th>
                <Table.Th>Cumplimiento a la fecha</Table.Th>
                <Table.Th>Vencidas</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {list.data.map((p) => (
                <Table.Tr key={p.id}>
                  <Table.Td>{link(p)}</Table.Td>
                  <Table.Td>{p.departamento.nombre}</Table.Td>
                  <Table.Td>{formatDate(p.fecha_inicio)}</Table.Td>
                  <Table.Td>
                    <PlanStatusBadge estado={p.estado} />
                  </Table.Td>
                  <Table.Td>
                    <Compliance plan={p} />
                  </Table.Td>
                  <Table.Td>
                    <Overdue plan={p} />
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>

          <Stack hiddenFrom="sm" gap="sm">
            {list.data.map((p) => (
              <Card key={p.id} withBorder padding="sm">
                <Group justify="space-between" wrap="nowrap" mb={4} align="flex-start">
                  {link(p)}
                  <PlanStatusBadge estado={p.estado} />
                </Group>
                <Text size="sm" c="dimmed">
                  {p.departamento.nombre} · desde {formatDate(p.fecha_inicio)}
                </Text>
                <Group gap="lg" mt={4}>
                  <Group gap={4}>
                    <Text size="sm" c="dimmed">
                      Cumplimiento:
                    </Text>
                    <Compliance plan={p} />
                  </Group>
                  <Group gap={4}>
                    <Text size="sm" c="dimmed">
                      Vencidas:
                    </Text>
                    <Overdue plan={p} />
                  </Group>
                </Group>
              </Card>
            ))}
          </Stack>
        </>
      )}

      <Modal opened={creating} onClose={() => setCreating(false)} title="Nuevo plan" fullScreen={fullScreen}>
        {creating && <PlanForm plan={null} onDone={(p) => navigate(`/planes/${p.id}`)} />}
      </Modal>
    </Stack>
  )
}
