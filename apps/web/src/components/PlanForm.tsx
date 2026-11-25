import { Button, Group, SegmentedControl, Select, Stack, Text, TextInput } from '@mantine/core'
import { type FormEvent, useState } from 'react'

import { useDepartments } from '../departments'
import { fieldErrors } from '../fieldErrors'
import { type Plan, useCreatePlan, useUpdatePlan } from '../plans'
import { ErrorAlert } from './ConflictDetails'

/**
 * Alta (departamento, título, fechas de inicio y de finalización, borrador o activo) o edición (título y fechas).
 * La fecha de finalización es obligatoria en todo plan nuevo; una vez puesta no se vacía.
 */
export function PlanForm({ plan, onDone }: { plan: Plan | null; onDone: (plan: Plan) => void }) {
  const create = useCreatePlan()
  const update = useUpdatePlan()
  const mutation = plan ? update : create
  const departments = useDepartments(plan === null)
  const [form, setForm] = useState({
    departamento_id: plan ? String(plan.departamento_id) : '',
    titulo: plan?.titulo ?? '',
    fecha_inicio: plan?.fecha_inicio ?? '',
    fecha_fin: plan?.fecha_fin ?? '',
    estado: 'activo' as 'borrador' | 'activo',
  })
  const errors = fieldErrors(mutation.error)

  function onSubmit(e: FormEvent) {
    e.preventDefault()
    if (plan) {
      update.mutate(
        {
          id: plan.id,
          titulo: form.titulo.trim(),
          fecha_inicio: form.fecha_inicio,
          ...(form.fecha_fin ? { fecha_fin: form.fecha_fin } : {}),
        },
        { onSuccess: onDone },
      )
    } else {
      create.mutate(
        {
          departamento_id: Number(form.departamento_id),
          titulo: form.titulo.trim(),
          fecha_inicio: form.fecha_inicio,
          fecha_fin: form.fecha_fin,
          estado: form.estado,
        },
        { onSuccess: onDone },
      )
    }
  }

  const options = (departments.data ?? [])
    .filter((d) => d.activo)
    .map((d) => ({ value: String(d.id), label: `${d.codigo} · ${d.nombre}` }))
  // Planes anteriores a la fase 8 pueden seguir sin fecha de finalización; los nuevos la exigen
  const endRequired = plan === null || plan.fecha_fin !== null
  const complete =
    form.titulo.trim() && form.fecha_inicio && (!endRequired || form.fecha_fin) && (plan || form.departamento_id)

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
        <TextInput
          type="date"
          label="Fecha de finalización"
          description="Meta del plan: el tablero cuenta los días que faltan hasta esta fecha"
          required={endRequired}
          min={form.fecha_inicio || undefined}
          value={form.fecha_fin}
          error={errors.fecha_fin}
          onChange={(e) => setForm({ ...form, fecha_fin: e.currentTarget.value })}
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
