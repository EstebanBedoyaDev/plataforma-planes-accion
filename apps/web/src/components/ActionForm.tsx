import { Alert, Autocomplete, Button, Group, Select, SimpleGrid, Stack, Text, Textarea, TextInput } from '@mantine/core'
import { type FormEvent, useState } from 'react'

import { ApiError } from '../api'
import { fieldErrors } from '../fieldErrors'
import { FINDING_TYPE_LABEL, formatDate, PRIORITY_LABEL } from '../labels'
import {
  type Action,
  type ActionInput,
  type FindingType,
  type Priority,
  suggestDueDate,
  useCreateAction,
  usePossibleResponsibles,
  useSuggestions,
  useUpdateAction,
} from '../plans'
import { ErrorAlert } from './ConflictDetails'

const FINDING_TYPES = Object.entries(FINDING_TYPE_LABEL).map(([value, label]) => ({ value, label }))
const PRIORITIES = Object.entries(PRIORITY_LABEL).map(([value, label]) => ({ value, label }))

interface FormState {
  hallazgo: string
  accion: string
  evidencia_esperada: string
  tipo_hallazgo: string
  prioridad: string
  distrito: string
  finca: string
  categoria: string
  area: string
  fecha_inicio: string
  responsable_id: string
  fecha_limite: string
  motivo: string
}

function initial(a: Action | null): FormState {
  return {
    hallazgo: a?.hallazgo ?? '',
    accion: a?.accion ?? '',
    evidencia_esperada: a?.evidencia_esperada ?? '',
    tipo_hallazgo: a?.tipo_hallazgo ?? '',
    prioridad: a?.prioridad ?? 'media',
    distrito: a?.distrito ?? '',
    finca: a?.finca ?? '',
    categoria: a?.categoria ?? '',
    area: a?.area ?? '',
    fecha_inicio: a?.fecha_inicio ?? '',
    responsable_id: a?.responsable ? String(a.responsable.id) : '',
    fecha_limite: a?.fecha_limite ?? '',
    motivo: '',
  }
}

function toInput(f: FormState): ActionInput {
  return {
    hallazgo: f.hallazgo.trim() || null,
    accion: f.accion.trim(),
    evidencia_esperada: f.evidencia_esperada.trim() || null,
    tipo_hallazgo: (f.tipo_hallazgo || null) as FindingType | null,
    prioridad: f.prioridad as Priority,
    distrito: f.distrito.trim() || null,
    finca: f.finca.trim() || null,
    categoria: f.categoria.trim() || null,
    area: f.area.trim() || null,
    fecha_inicio: f.fecha_inicio || null,
    responsable_id: f.responsable_id ? Number(f.responsable_id) : null,
    fecha_limite: f.fecha_limite,
  }
}

/** Alta o edición de una acción. Al editar se envían solo los campos cambiados; cambiar la fecha límite exige motivo. */
export function ActionForm({
  planId,
  action,
  responsibleRequired = false,
  planEnd = null,
  onDone,
}: {
  planId: number
  action: Action | null
  /** `responsable_obligatorio` del plan (lo calcula la API); solo aplica al crear. */
  responsibleRequired?: boolean
  /** Fecha de finalización del plan (AAAA-MM-DD): una fecha límite posterior se guarda, pero se advierte. */
  planEnd?: string | null
  onDone: () => void
}) {
  const create = useCreateAction()
  const update = useUpdateAction()
  const mutation = action ? update : create
  const responsibles = usePossibleResponsibles(planId, true)
  const suggestions = useSuggestions(planId, true)
  const [form, setForm] = useState(() => initial(action))
  const [shortcut, setShortcut] = useState<{ loading: number | null; error: unknown }>({ loading: null, error: null })
  const errors = fieldErrors(mutation.error)
  const set = (patch: Partial<FormState>) => setForm((f) => ({ ...f, ...patch }))

  const dueChanged = action !== null && form.fecha_limite !== action.fecha_limite
  // Fechas AAAA-MM-DD: el orden de texto es el orden de fechas
  const pastPlanEnd = planEnd !== null && form.fecha_limite !== '' && form.fecha_limite > planEnd
  const canPickResponsible = action === null || action.responsable_editable
  const mustPickResponsible = action === null && responsibleRequired

  // El responsable actual se muestra aunque no esté en la lista (p. ej. ya no puede serlo)
  const options = (responsibles.data ?? []).map((u) => ({ value: String(u.id), label: u.nombre }))
  if (action?.responsable && !options.some((o) => o.value === String(action.responsable?.id))) {
    options.unshift({ value: String(action.responsable.id), label: action.responsable.nombre })
  }

  async function applyShortcut(months: 1 | 2 | 3) {
    setShortcut({ loading: months, error: null })
    try {
      const r = await suggestDueDate(months, form.fecha_inicio || null)
      set({ fecha_limite: r.fecha_limite })
      setShortcut({ loading: null, error: null })
    } catch (e) {
      setShortcut({ loading: null, error: e })
    }
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault()
    const body = toInput(form)
    if (!action) {
      create.mutate({ planId, ...body }, { onSuccess: onDone })
      return
    }
    const before = toInput(initial(action))
    const changes: Partial<ActionInput> = {}
    for (const key of Object.keys(body) as (keyof ActionInput)[]) {
      if (body[key] !== before[key]) Object.assign(changes, { [key]: body[key] })
    }
    if (!Object.keys(changes).length) {
      onDone()
      return
    }
    update.mutate(
      { id: action.id, ...changes, ...(dueChanged ? { motivo: form.motivo.trim() } : {}) },
      { onSuccess: onDone },
    )
  }

  const complete =
    form.accion.trim() &&
    form.fecha_limite &&
    (!dueChanged || form.motivo.trim()) &&
    (!mustPickResponsible || form.responsable_id)

  return (
    <form onSubmit={onSubmit} noValidate>
      <Stack gap="sm">
        <ErrorAlert error={mutation.error} />
        <Textarea
          label="Hallazgo"
          description="No conformidad u observación detectada"
          autosize
          minRows={2}
          maxLength={5000}
          value={form.hallazgo}
          error={errors.hallazgo}
          onChange={(e) => set({ hallazgo: e.currentTarget.value })}
        />
        <Textarea
          label="Acción"
          description="Qué se hará para corregirlo"
          required
          autosize
          minRows={2}
          maxLength={5000}
          value={form.accion}
          error={errors.accion}
          onChange={(e) => set({ accion: e.currentTarget.value })}
        />
        <Textarea
          label="Evidencia esperada"
          description="Qué documento demuestra el cierre"
          autosize
          minRows={1}
          maxLength={5000}
          value={form.evidencia_esperada}
          error={errors.evidencia_esperada}
          onChange={(e) => set({ evidencia_esperada: e.currentTarget.value })}
        />
        <SimpleGrid cols={{ base: 1, xs: 2 }}>
          <Select
            label="Tipo de hallazgo"
            placeholder="Sin tipo"
            clearable
            data={FINDING_TYPES}
            value={form.tipo_hallazgo || null}
            error={errors.tipo_hallazgo}
            onChange={(v) => set({ tipo_hallazgo: v ?? '' })}
          />
          <Select
            label="Prioridad"
            required
            allowDeselect={false}
            data={PRIORITIES}
            value={form.prioridad}
            error={errors.prioridad}
            onChange={(v) => set({ prioridad: v ?? 'media' })}
          />
        </SimpleGrid>
        <SimpleGrid cols={{ base: 1, xs: 2, sm: 4 }}>
          <Autocomplete
            label="Área"
            maxLength={100}
            data={suggestions.data?.areas ?? []}
            value={form.area}
            error={errors.area}
            onChange={(v) => set({ area: v })}
          />
          <Autocomplete
            label="Distrito"
            maxLength={100}
            data={suggestions.data?.distritos ?? []}
            value={form.distrito}
            error={errors.distrito}
            onChange={(v) => set({ distrito: v })}
          />
          <Autocomplete
            label="Finca"
            maxLength={100}
            data={suggestions.data?.fincas ?? []}
            value={form.finca}
            error={errors.finca}
            onChange={(v) => set({ finca: v })}
          />
          <Autocomplete
            label="Categoría"
            maxLength={100}
            data={suggestions.data?.categorias ?? []}
            value={form.categoria}
            error={errors.categoria}
            onChange={(v) => set({ categoria: v })}
          />
        </SimpleGrid>
        <Select
          label="Responsable"
          placeholder={mustPickResponsible ? 'Elige al responsable' : 'Sin asignar'}
          searchable
          clearable={!mustPickResponsible}
          required={mustPickResponsible}
          disabled={!canPickResponsible}
          description={
            canPickResponsible
              ? 'Miembros activos del departamento y aprobadores'
              : 'En revisión no se cambia el responsable: primero se rechaza la evidencia'
          }
          data={options}
          value={form.responsable_id || null}
          error={errors.responsable_id ?? (responsibles.isError ? 'No se pudo cargar la lista de responsables' : undefined)}
          onChange={(v) => set({ responsable_id: v ?? '' })}
        />
        <TextInput
          type="date"
          label="Fecha de inicio"
          value={form.fecha_inicio}
          error={errors.fecha_inicio}
          onChange={(e) => set({ fecha_inicio: e.currentTarget.value })}
        />
        <Stack gap={4}>
          <TextInput
            type="date"
            label="Fecha límite"
            required
            value={form.fecha_limite}
            error={errors.fecha_limite}
            onChange={(e) => set({ fecha_limite: e.currentTarget.value })}
          />
          <Group gap="xs">
            <Text size="xs" c="dimmed">
              Plazo desde {form.fecha_inicio ? 'la fecha de inicio' : 'hoy'}:
            </Text>
            {([1, 2, 3] as const).map((m) => (
              <Button
                key={m}
                size="compact-xs"
                variant="light"
                loading={shortcut.loading === m}
                onClick={() => void applyShortcut(m)}
              >
                +{m} {m === 1 ? 'mes' : 'meses'}
              </Button>
            ))}
          </Group>
          {pastPlanEnd && planEnd && (
            <Alert color="yellow" variant="light" p="xs">
              <Text size="sm">
                La fecha límite es posterior a la finalización del plan ({formatDate(planEnd)}). Se puede guardar
                así, pero la acción terminaría fuera del plan.
              </Text>
            </Alert>
          )}
          {shortcut.error instanceof ApiError && (
            <Text size="xs" c="red">
              {shortcut.error.message}
            </Text>
          )}
        </Stack>
        {dueChanged && (
          <>
            <Alert color="yellow" variant="light" p="xs">
              <Text size="sm">
                Cambias la fecha límite del {formatDate(action.fecha_limite)} al {formatDate(form.fecha_limite)}. La
                fecha original ({formatDate(action.fecha_limite_original)}) se conserva.
              </Text>
            </Alert>
            <Textarea
              label="Motivo del cambio de fecha"
              required
              autosize
              minRows={2}
              maxLength={1000}
              value={form.motivo}
              error={errors.motivo}
              onChange={(e) => set({ motivo: e.currentTarget.value })}
            />
          </>
        )}
        <Group justify="flex-end" mt="xs">
          <Button variant="default" onClick={onDone}>
            Cancelar
          </Button>
          <Button type="submit" loading={mutation.isPending} disabled={!complete}>
            {action ? 'Guardar cambios' : 'Crear acción'}
          </Button>
        </Group>
      </Stack>
    </form>
  )
}
