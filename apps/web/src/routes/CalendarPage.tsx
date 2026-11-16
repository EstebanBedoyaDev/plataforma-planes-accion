import type { DatesSetArg, EventClickArg, EventContentArg, EventMountArg } from '@fullcalendar/core'
import esLocale from '@fullcalendar/core/locales/es'
import dayGridPlugin from '@fullcalendar/daygrid'
import listPlugin from '@fullcalendar/list'
import FullCalendar from '@fullcalendar/react'
import { Checkbox, Group, Loader, Select, Stack, Text, Title } from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { useMemo, useState } from 'react'
import { useNavigate, useOutletContext } from 'react-router'

import type { Me } from '../auth'
import { useCalendar } from '../calendar'
import { apiRange, type CalendarEntry, entryLabel, filterEntries, toEvents } from '../calendarEvents'
import { ErrorAlert } from '../components/ConflictDetails'
import { NoAccess } from '../components/NoAccess'
import { useDepartments } from '../departments'
import { formatCutoff } from '../labels'
import classes from './CalendarPage.module.css'

/**
 * Fechas límite de las acciones de planes activos que el usuario puede ver (la API decide la visibilidad).
 * Todo en días completos con `timeZone: 'UTC'` y "hoy" de la planta (`hoy_planta`), nunca el reloj del navegador.
 */
export default function CalendarPage() {
  const me = useOutletContext<Me>()
  const navigate = useNavigate()
  const mobile = useMediaQuery('(max-width: 36em)')
  const [range, setRange] = useState<{ desde: string; hasta: string } | null>(null)
  const [departamentoId, setDepartamentoId] = useState<string | null>(null)
  const [soloMias, setSoloMias] = useState(false)
  const [hideClosed, setHideClosed] = useState(false)
  const [showCancelled, setShowCancelled] = useState(false)
  // Mes que se está viendo (para no perderlo al pasar de rejilla a lista y viceversa)
  const [visibleMonth, setVisibleMonth] = useState<string | null>(null)

  const departments = useDepartments(me.permisos.ver_planes)
  const calendar = useCalendar({
    range,
    departamentoId: departamentoId ? Number(departamentoId) : null,
    soloMias,
  })
  const events = useMemo(
    () => toEvents(filterEntries(calendar.data?.entradas ?? [], { hideClosed, showCancelled })),
    [calendar.data, hideClosed, showCancelled],
  )

  if (!me.permisos.ver_planes) return <NoAccess />
  if (calendar.isPending) return <Loader aria-label="Cargando" />
  if (calendar.isError && !calendar.data) return <ErrorAlert error={calendar.error} />

  const hoy = calendar.data.hoy_planta
  const deptOptions = (departments.data ?? [])
    .filter((d) => d.activo)
    .map((d) => ({ value: String(d.id), label: `${d.codigo} · ${d.nombre}` }))

  const onDatesSet = (arg: DatesSetArg) => {
    const next = apiRange(arg.start, arg.end)
    setRange((prev) => (prev?.desde === next.desde && prev?.hasta === next.hasta ? prev : next))
    setVisibleMonth(arg.view.currentStart.toISOString().slice(0, 10))
  }

  const onEventClick = (arg: EventClickArg) => {
    arg.jsEvent.preventDefault() // navegación dentro de la app, sin recargar
    navigate(arg.event.url)
  }

  const onEventMount = (arg: EventMountArg) => {
    const label = entryLabel(arg.event.extendedProps.entry as CalendarEntry)
    arg.el.setAttribute('title', label)
    arg.el.setAttribute('aria-label', label)
  }

  return (
    <Stack gap="md">
      <Stack gap={4}>
        <Title order={1} size="h2">
          Calendario
        </Title>
        <Text size="sm" c="dimmed">
          Fechas límite de las acciones de planes activos. {formatCutoff(hoy)} (hoy en la planta).
        </Text>
      </Stack>

      <Group gap="md" align="flex-end">
        {deptOptions.length > 1 && (
          <Select
            label="Departamento"
            placeholder="Todos"
            clearable
            w={240}
            data={deptOptions}
            value={departamentoId}
            onChange={setDepartamentoId}
          />
        )}
        <Checkbox label="Solo mis acciones" checked={soloMias} onChange={(e) => setSoloMias(e.currentTarget.checked)} />
        <Checkbox
          label="Ocultar cerradas"
          checked={hideClosed}
          onChange={(e) => setHideClosed(e.currentTarget.checked)}
        />
        <Checkbox
          label="Mostrar canceladas"
          checked={showCancelled}
          onChange={(e) => setShowCancelled(e.currentTarget.checked)}
        />
        {calendar.isFetching && <Loader size="xs" aria-label="Actualizando" />}
      </Group>
      {calendar.isError && <ErrorAlert error={calendar.error} />}

      <div className={classes.calendar}>
        <FullCalendar
          // Al cambiar de rejilla a lista se vuelve a montar en el mes que se estaba viendo
          key={mobile ? 'lista' : 'mes'}
          plugins={[dayGridPlugin, listPlugin]}
          initialView={mobile ? 'listMonth' : 'dayGridMonth'}
          initialDate={visibleMonth ?? hoy}
          now={hoy}
          timeZone="UTC"
          locale={esLocale}
          firstDay={1}
          height="auto"
          headerToolbar={{ left: 'prev,next today', center: 'title', right: '' }}
          buttonText={{ today: 'Hoy' }}
          buttonHints={{ prev: 'Mes anterior', next: 'Mes siguiente', today: 'Ir a hoy (en la planta)' }}
          dayMaxEvents={3}
          moreLinkText={(n) => `+${n} más`}
          moreLinkHint={(n) => `Ver ${n} acciones más de este día`}
          noEventsText="No hay acciones con fecha límite en este mes."
          events={events}
          eventContent={renderEvent}
          eventClick={onEventClick}
          eventDidMount={onEventMount}
          datesSet={onDatesSet}
        />
      </div>
    </Stack>
  )
}

/** Condición (texto, no solo color) + departamento, N.º y acción. */
function renderEvent(arg: EventContentArg) {
  return (
    <span className={classes.event}>
      <strong>{arg.event.extendedProps.conditionText as string}</strong> · {arg.event.title}
    </span>
  )
}
