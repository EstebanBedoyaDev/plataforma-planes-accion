import {
  Button,
  Group,
  MultiSelect,
  NumberInput,
  Select,
  SimpleGrid,
  Stack,
  Text,
  Textarea,
  TextInput,
} from '@mantine/core'
import { type FormEvent, useState } from 'react'

import {
  CATEGORIES,
  type Contractor,
  type ContractorCategory,
  type ContractorInput,
  type ContractorRisk,
  type ContractorScope,
  contractorChanges,
  useCreateContractor,
  useUpdateContractor,
} from '../contractors'
import { fieldErrors } from '../fieldErrors'
import { CONTRACTOR_CATEGORY_LABEL, CONTRACTOR_RISK_LABEL, CONTRACTOR_SCOPE_LABEL } from '../labels'
import { ErrorAlert } from './ConflictDetails'

type TextKey =
  | 'nombre'
  | 'contacto'
  | 'telefono'
  | 'correo'
  | 'finca'
  | 'area_usuaria'
  | 'servicio'
  | 'razon_social'
  | 'nit'
  | 'representante_legal'
  | 'subcontratistas'

interface FormState {
  text: Record<TextKey, string>
  categorias: ContractorCategory[]
  trabajadores_asignados: number | ''
  trabajadores_totales: number | ''
  usa_subcontratistas: 'si' | 'no' | null
  alcance: ContractorScope | null
  riesgo: ContractorRisk | null
}

const TEXT_KEYS: TextKey[] = [
  'nombre',
  'contacto',
  'telefono',
  'correo',
  'finca',
  'area_usuaria',
  'servicio',
  'razon_social',
  'nit',
  'representante_legal',
  'subcontratistas',
]

function initial(c: Contractor | null): FormState {
  return {
    text: Object.fromEntries(TEXT_KEYS.map((k) => [k, (c?.[k] as string | null) ?? ''])) as Record<TextKey, string>,
    categorias: c?.categorias ?? [],
    trabajadores_asignados: c?.trabajadores_asignados ?? '',
    trabajadores_totales: c?.trabajadores_totales ?? '',
    usa_subcontratistas: c?.usa_subcontratistas == null ? null : c.usa_subcontratistas ? 'si' : 'no',
    alcance: c?.alcance ?? null,
    riesgo: c?.riesgo ?? null,
  }
}

function toInput(f: FormState): ContractorInput {
  return {
    ...f.text,
    categorias: f.categorias,
    trabajadores_asignados: f.trabajadores_asignados === '' ? null : f.trabajadores_asignados,
    trabajadores_totales: f.trabajadores_totales === '' ? null : f.trabajadores_totales,
    usa_subcontratistas: f.usa_subcontratistas === null ? null : f.usa_subcontratistas === 'si',
    alcance: f.alcance,
    riesgo: f.riesgo,
  }
}

const options = (labels: Record<string, string>) => Object.entries(labels).map(([value, label]) => ({ value, label }))

interface Props {
  contractor: Contractor | null // null = alta
  onClose: () => void
  onSaved?: (c: Contractor) => void
}

/** Ficha del contratista: contacto y datos de la sección 0 del CUM-FOR-RSPO-01. La API valida todo. */
export function ContractorForm({ contractor, onClose, onSaved }: Props) {
  const create = useCreateContractor()
  const update = useUpdateContractor()
  const mutation = contractor ? update : create
  const [form, setForm] = useState<FormState>(() => initial(contractor))
  const errors = fieldErrors(mutation.error)
  const setText = (k: TextKey, v: string) => setForm({ ...form, text: { ...form.text, [k]: v } })
  const text = (k: TextKey, label: string, max: number, extra: object = {}) => (
    <TextInput
      label={label}
      maxLength={max}
      value={form.text[k]}
      error={errors[k]}
      onChange={(e) => setText(k, e.currentTarget.value)}
      {...extra}
    />
  )

  function onSubmit(e: FormEvent) {
    e.preventDefault()
    const input = toInput(form)
    const done = (c: Contractor) => {
      onSaved?.(c)
      onClose()
    }
    if (!contractor) {
      // Alta: sin dato = no se envía
      const body = Object.fromEntries(
        Object.entries(input).filter(([, v]) => v !== null && v !== '' && !(Array.isArray(v) && !v.length)),
      )
      create.mutate({ ...body, categorias: form.categorias }, { onSuccess: done })
      return
    }
    const changes = contractorChanges(contractor, input)
    if (!Object.keys(changes).length) return onClose()
    update.mutate({ id: contractor.id, changes }, { onSuccess: done })
  }

  return (
    <form onSubmit={onSubmit} noValidate>
      <Stack gap="sm">
        <ErrorAlert error={mutation.error} title="No se pudo guardar" />
        {text('nombre', 'Empresa / nombre comercial', 160, { required: true })}
        <MultiSelect
          label="Categorías"
          description="Una o varias; responde un solo cuestionario"
          required
          data={CATEGORIES.map((c) => ({ value: c, label: CONTRACTOR_CATEGORY_LABEL[c] }))}
          value={form.categorias}
          error={errors.categorias}
          onChange={(v) => setForm({ ...form, categorias: v as ContractorCategory[] })}
        />
        <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm">
          {text('contacto', 'Contacto', 160)}
          {text('telefono', 'Teléfono', 60, { inputMode: 'tel' })}
          {text('correo', 'Correo (opcional)', 190, { type: 'email', inputMode: 'email' })}
          {text('servicio', 'Servicio', 160)}
          {text('finca', 'Finca', 100)}
          {text('area_usuaria', 'Área usuaria', 100)}
        </SimpleGrid>

        <Text size="sm" fw={600} mt="xs">
          Datos generales (sección 0 del cuestionario)
        </Text>
        <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm">
          {text('razon_social', 'Razón social', 200)}
          {text('nit', 'NIT', 30)}
          {text('representante_legal', 'Representante legal', 160)}
          <Select
            label="Alcance de la actividad"
            description="Trazabilidad aplica en cadena de suministro y cultivo o extractora"
            data={options(CONTRACTOR_SCOPE_LABEL)}
            value={form.alcance}
            error={errors.alcance}
            clearable
            onChange={(v) => setForm({ ...form, alcance: v as ContractorScope | null })}
          />
          <NumberInput
            label="Trabajadores asignados al servicio"
            description="Define qué requisitos de SSO aplican (menos de 10 o 10 y más)"
            min={0}
            max={100000}
            allowDecimal={false}
            allowNegative={false}
            value={form.trabajadores_asignados}
            error={errors.trabajadores_asignados}
            onChange={(v) => setForm({ ...form, trabajadores_asignados: typeof v === 'number' ? v : '' })}
          />
          <NumberInput
            label="Trabajadores totales"
            min={0}
            max={100000}
            allowDecimal={false}
            allowNegative={false}
            value={form.trabajadores_totales}
            error={errors.trabajadores_totales}
            onChange={(v) => setForm({ ...form, trabajadores_totales: typeof v === 'number' ? v : '' })}
          />
          <Select
            label="Nivel de riesgo"
            data={options(CONTRACTOR_RISK_LABEL)}
            value={form.riesgo}
            error={errors.riesgo}
            clearable
            onChange={(v) => setForm({ ...form, riesgo: v as ContractorRisk | null })}
          />
          <Select
            label="¿Usa subcontratistas?"
            data={[
              { value: 'si', label: 'Sí' },
              { value: 'no', label: 'No' },
            ]}
            value={form.usa_subcontratistas}
            error={errors.usa_subcontratistas}
            clearable
            onChange={(v) => setForm({ ...form, usa_subcontratistas: v as 'si' | 'no' | null })}
          />
        </SimpleGrid>
        {form.usa_subcontratistas === 'si' && (
          <Textarea
            label="¿Quiénes?"
            maxLength={500}
            autosize
            minRows={2}
            value={form.text.subcontratistas}
            error={errors.subcontratistas}
            onChange={(e) => setText('subcontratistas', e.currentTarget.value)}
          />
        )}

        <Group justify="flex-end" mt="xs">
          <Button variant="default" onClick={onClose}>
            Cancelar
          </Button>
          <Button
            type="submit"
            loading={mutation.isPending}
            disabled={!form.text.nombre.trim() || form.categorias.length === 0}
          >
            {contractor ? 'Guardar cambios' : 'Crear contratista'}
          </Button>
        </Group>
      </Stack>
    </form>
  )
}
