import { Button, Group, Loader, Modal, Select, SimpleGrid, Stack, Text, Title } from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { useMemo, useState } from 'react'
import { useNavigate, useOutletContext, useSearchParams } from 'react-router'

import type { Me } from '../auth'
import { ErrorAlert } from '../components/ConflictDetails'
import { NoAccess } from '../components/NoAccess'
import { PlanCard } from '../components/PlanCard'
import { PlanForm } from '../components/PlanForm'
import { PLAN_STATUS_LABEL } from '../labels'
import { type PlanStatus, usePlans } from '../plans'

const STATUS_OPTIONS = (['borrador', 'activo', 'cerrado'] as const).map((s) => ({
  value: s,
  label: PLAN_STATUS_LABEL[s],
}))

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

  return (
    <Stack gap="md">
      <Group justify="space-between">
        <Title order={1} size="h2">
          Gestión de actividades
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
        <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }} spacing="md">
          {list.data.map((p, i) => (
            <PlanCard key={p.id} plan={p} index={i} />
          ))}
        </SimpleGrid>
      )}

      <Modal opened={creating} onClose={() => setCreating(false)} title="Nuevo plan" fullScreen={fullScreen}>
        {creating && <PlanForm plan={null} onDone={(p) => navigate(`/planes/${p.id}`)} />}
      </Modal>
    </Stack>
  )
}
