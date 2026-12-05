import { Button, Collapse, Group, Select, SimpleGrid, Stack, Switch, Text, TextInput } from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { IconAdjustmentsHorizontal, IconSearch } from '@tabler/icons-react'
import { useState } from 'react'

import {
  activeCount,
  ALMOST_DONE_PCT,
  type ActionFilters,
  type FilterOptions,
  hasFilters,
  NO_FILTERS,
  SELECT_KEYS,
  SELECT_LABEL,
  type SelectKey,
} from '../actionFilters'
import { actionsText } from '../reschedule'

/**
 * Buscar y filtrar las acciones del plan (Lista y Cronograma; decisión del cliente, 2026-12-05). Solo muestra los
 * filtros con datos en el plan (`filterOptions`). En celular, el buscador y el contador quedan a la vista y lo demás
 * se pliega tras «Filtros (n)».
 */
export function ActionFilterBar({
  filters,
  options,
  shown,
  total,
  onChange,
}: {
  filters: ActionFilters
  options: FilterOptions
  shown: number
  total: number
  onChange: (f: ActionFilters) => void
}) {
  const mobile = useMediaQuery('(max-width: 36em)')
  const [open, setOpen] = useState(false)
  const set = (k: SelectKey, v: string | null) => onChange({ ...filters, [k]: v ?? undefined })
  const visible = SELECT_KEYS.filter((k) => options[k].length > 0)
  const count = activeCount(filters)
  return (
    <Stack gap="xs" role="search" aria-label="Buscar y filtrar acciones">
      <Group gap="sm" align="flex-end" wrap="wrap">
        <TextInput
          label="Buscar"
          placeholder="N.º o texto de la acción o del hallazgo"
          leftSection={<IconSearch size={16} aria-hidden />}
          value={filters.q}
          onChange={(e) => onChange({ ...filters, q: e.currentTarget.value })}
          w={{ base: '100%', sm: 340 }}
        />
        {mobile && (
          <Button
            variant="default"
            leftSection={<IconAdjustmentsHorizontal size={16} aria-hidden />}
            aria-expanded={open}
            onClick={() => setOpen((o) => !o)}
          >
            Filtros{count > 0 ? ` (${count})` : ''}
          </Button>
        )}
        <Text size="sm" c="dimmed" aria-live="polite">
          {shown === total ? actionsText(total) : `${shown} de ${actionsText(total)}`}
        </Text>
        {hasFilters(filters) && (
          <Button variant="subtle" size="compact-sm" onClick={() => onChange(NO_FILTERS)}>
            Limpiar filtros
          </Button>
        )}
      </Group>
      <Collapse expanded={!mobile || open}>
        <Stack gap="xs">
          <SimpleGrid cols={{ base: 2, sm: 4, lg: 8 }} spacing="xs">
            {visible.map((k) => (
              <Select
                key={k}
                size="xs"
                label={SELECT_LABEL[k]}
                placeholder="Todos"
                clearable
                searchable
                data={options[k]}
                value={filters[k] ?? null}
                onChange={(v) => set(k, v)}
              />
            ))}
          </SimpleGrid>
          <Switch
            label={`Casi listas (abiertas con avance ≥ ${ALMOST_DONE_PCT} %)`}
            checked={filters.casiListas}
            onChange={(e) => onChange({ ...filters, casiListas: e.currentTarget.checked })}
          />
        </Stack>
      </Collapse>
    </Stack>
  )
}
