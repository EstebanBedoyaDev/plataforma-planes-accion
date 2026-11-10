import { Button, Group, SegmentedControl, Select, Stack, Text, TextInput } from '@mantine/core'
import { type FormEvent, useState } from 'react'

import { useDepartments } from '../departments'
import { fieldErrors } from '../fieldErrors'
import { type Plan, useCreatePlan, useUpdatePlan } from '../plans'
import { ErrorAlert } from './ConflictDetails'

/** Alta (departamento, título, fecha de inicio, borrador o activo) o edición (título y fecha de inicio). */
export function PlanForm({ plan, onDone }: { plan: Plan | null; onDone: (plan: Plan) => void }) {
  const create = useCreatePlan()
  const update = useUpdatePlan()
  const mutation = plan ? update : create
  const departments = useDepartments(plan === null)
  const [form, setForm] = useState({
    departamento_id: plan ? String(plan.departamento_id) : '',
    titulo: plan?.titulo ?? '',
    fecha_inicio: plan?.fecha_inicio ?? '',
    estado: 'activo' as 'borrador' | 'activo',
  })
  const errors = fieldErrors(mutation.error)

  function onSubmit(e: FormEvent) {
    e.preventDefault()
    if (plan) {
      update.mutate({ id: plan.id, titulo: form.titulo.trim(), fecha_inicio: form.fecha_inicio }, { onSuccess: onDone })
    } else {
      create.mutate(
        {
          departamento_id: Number(form.departamento_id),
          titulo: form.titulo.trim(),
          fecha_inicio: form.fecha_inicio,
          estado: form.estado,
        },
        { onSuccess: onDone },
      )
    }
  }

  const options = (departments.data ?? [])
    .filter((d) => d.activo)
    .map((d) => ({ value: String(d.id), label: `${d.codigo} · ${d.nombre}` }))
  const complete = form.titulo.trim() && form.fecha_inicio && (plan || form.departamento_id)

  return (
    <form onSubmit={onSubmit} noValidate>
      <Stack gap="sm">
        <ErrorAlert error={mutation.error} />
        {plan ? (
          <Text size="sm">
            Departamento: <b>{plan.departamento.nombre}</b> (no cambia después de crear el plan)
          </Text>
        ) : (
          <Select
            label="Departamento"
            required
            searchable
            data={options}
            value={form.departamento_id || null}
            error={errors.departamento_id ?? (departments.isError ? 'No se pudieron cargar los departamentos' : undefined)}
            onChange={(v) => setForm({ ...form, departamento_id: v ?? '' })}
          />
        )}
        <TextInput
          label="Título"
          required
          maxLength={255}
          value={form.titulo}
          error={errors.titulo}
          onChange={(e) => setForm({ ...form, titulo: e.currentTarget.value })}
        />
        <TextInput
          type="date"
          label="Fecha de inicio"
          required
          value={form.fecha_inicio}
          error={errors.fecha_inicio}
          onChange={(e) => setForm({ ...form, fecha_inicio: e.currentTarget.value })}
        />
        {!plan && (
          <Stack gap={4}>
            <Text size="sm" fw={500}>
              Estado inicial
            </Text>
            <SegmentedControl
              value={form.estado}
              onChange={(v) => setForm({ ...form, estado: v as 'borrador' | 'activo' })}
              data={[
                { value: 'activo', label: 'Activo' },
                { value: 'borrador', label: 'Borrador' },
              ]}
            />
            <Text size="xs" c="dimmed">
              En borrador se preparan las acciones, pero no cambian de estado hasta activar el plan.
            </Text>
          </Stack>
        )}
        <Group justify="flex-end" mt="xs">
          <Button type="submit" loading={mutation.isPending} disabled={!complete}>
            {plan ? 'Guardar cambios' : 'Crear plan'}
          </Button>
        </Group>
      </Stack>
    </form>
  )
}
