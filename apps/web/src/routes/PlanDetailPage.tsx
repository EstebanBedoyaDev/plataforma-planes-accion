import { Anchor, Button, Group, Loader, Modal, SegmentedControl, Select, Stack, Text, Title } from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { lazy, Suspense, useMemo, useState } from 'react'
import { Link, useOutletContext, useParams, useSearchParams } from 'react-router'

import { ApiError } from '../api'
import { type Me, useEvidencesEnabled } from '../auth'
import { ActionForm } from '../components/ActionForm'
import { ActionCard, ActionDetail, ActionTable } from '../components/ActionViews'
import { ErrorAlert } from '../components/ConflictDetails'
import { showReview, withoutReview } from '../completion'
import { originalFilePath, useDownload } from '../evidences'
import { IndicatorCards } from '../components/IndicatorCards'
import { NoAccess } from '../components/NoAccess'
import { PlanGantt } from '../components/PlanGantt'
import { PlanForm } from '../components/PlanForm'
import { PlanStatusButtons } from '../components/PlanStatusButtons'
import { RescheduleModal } from '../components/RescheduleModal'
import { byUrgency, CONDITION_LABEL, CONDITION_URGENCY, formatCutoff, formatDate } from '../labels'
import { usePlan } from '../plans'
import { rescheduleTargets } from '../reschedule'
import { PlanStatusBadge } from '../components/PlanStatusBadge'

// Los gráficos (@mantine/charts + recharts) se cargan solo al abrir el tablero
const PlanDashboard = lazy(() => import('../components/PlanDashboard'))

const VIEWS = ['lista', 'cronograma', 'tablero'] as const
type View = (typeof VIEWS)[number]

const CONDITION_OPTIONS = Object.keys(CONDITION_URGENCY)
  .sort((a, b) => CONDITION_URGENCY[a] - CONDITION_URGENCY[b])
  .map((c) => ({ value: c, label: CONDITION_LABEL[c] }))

export function PlanDetailPage() {
  const me = useOutletContext<Me>()
  const id = Number(useParams().id)
  const plan = usePlan(id)
  const fullScreen = useMediaQuery('(max-width: 36em)')
  // `?accion=ID` abre esa acción (enlace desde "Por revisar" y "Mis acciones abiertas");
  // `?vista=cronograma` muestra el Gantt y `?vista=tablero` el tablero (enlaces que se pueden compartir)
  const [searchParams, setSearchParams] = useSearchParams()
  const fromUrl = searchParams.get('vista')
  const view: View = VIEWS.find((v) => v === fromUrl) ?? 'lista'
  const setView = (v: string) =>
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev)
        if (v !== 'lista') next.set('vista', v)
        else next.delete('vista')
        return next
      },
      { replace: true },
    )
  const [viewing, setViewingState] = useState<number | null>(() => {
    const fromUrl = Number(searchParams.get('accion'))
    return Number.isInteger(fromUrl) && fromUrl > 0 ? fromUrl : null
  })
  const setViewing = (actionId: number | null) => {
    setViewingState(actionId)
    if (actionId === null && searchParams.has('accion')) {
      // Solo se quita `accion`: la vista elegida se conserva
      setSearchParams(
        (prev) => {
          const next = new URLSearchParams(prev)
          next.delete('accion')
          return next
        },
        { replace: true },
      )
    }
  }
  const download = useDownload()
  const [editing, setEditing] = useState<number | 'new' | null>(null)
  const [editingPlan, setEditingPlan] = useState(false)
  const [rescheduling, setRescheduling] = useState(false)
  const [condition, setCondition] = useState<string | null>(null)
  const evidences = useEvidencesEnabled()
  const review = showReview(evidences, (plan.data?.acciones ?? []).filter((a) => a.condicion === 'en_revision').length)
  // Orden por defecto: primero las vencidas (más atraso primero) y las por vencer
  const shown = useMemo(
    () => (plan.data?.acciones ?? []).filter((a) => !condition || a.condicion === condition).sort(byUrgency),
    [plan.data, condition],
  )

  if (!me.permisos.ver_planes) return <NoAccess />
  if (plan.isPending) return <Loader aria-label="Cargando" />
  if (plan.isError) {
    if (plan.error instanceof ApiError && plan.error.status === 404) {
      return (
        <Stack gap="sm">
          <Text>El plan no existe o no tienes acceso a él.</Text>
          <Anchor component={Link} to="/planes">
            Volver a planes
          </Anchor>
        </Stack>
      )
    }
    return <ErrorAlert error={plan.error} />
  }

  const p = plan.data
  // Se busca por id en los datos actuales: tras un cambio, el modal muestra la versión nueva
  const viewed = p.acciones.find((a) => a.id === viewing) ?? null
  const edited = typeof editing === 'number' ? (p.acciones.find((a) => a.id === editing) ?? null) : null

  return (
    <Stack gap="md">
      <Anchor component={Link} to="/planes" size="sm">
        ← Gestión de actividades
      </Anchor>
      <Group justify="space-between" align="flex-start">
        <Stack gap={4}>
          <Group gap="sm">
            <Title order={1} size="h2">
              {p.titulo}
            </Title>
            <PlanStatusBadge estado={p.estado} />
          </Group>
          <Text size="sm" c="dimmed">
            {p.departamento.nombre} · desde {formatDate(p.fecha_inicio)}
            {p.fecha_fin ? ` · finaliza ${formatDate(p.fecha_fin)}` : ' · sin fecha de finalización'} ·{' '}
            {p.acciones.length}{' '}
            {p.acciones.length === 1 ? 'acción' : 'acciones'}
          </Text>
        </Stack>
        <Group gap="xs">
          {p.archivo_original_descargable && (
            <Button
              size="sm"
              variant="default"
              loading={download.isPending}
              onClick={() => download.mutate({ path: originalFilePath(p.id) })}
            >
              Descargar archivo original
            </Button>
          )}
          {p.editable && (
            <Button size="sm" variant="default" onClick={() => setEditingPlan(true)}>
              Editar plan
            </Button>
          )}
          <PlanStatusButtons plan={p} />
        </Group>
      </Group>
      {download.isError && <ErrorAlert error={download.error} />}
      {/* En la vista Tablero no se repiten: el tablero ya muestra estos indicadores */}
      {view !== 'tablero' && <IndicatorCards ind={p.indicadores} cutoff={formatCutoff(p.hoy_planta)} />}

      {p.estado === 'borrador' && (
        <Text size="sm" c="dimmed">
          Plan en borrador: las acciones no cambian de estado hasta activarlo.
        </Text>
      )}

      <Group justify="space-between" align="flex-end">
        <Group gap="md" align="flex-end">
          <Title order={2} size="h3">
            Acciones
          </Title>
          {p.acciones.length > 0 && (
            <SegmentedControl
              size="xs"
              aria-label="Vista de las acciones"
              data={[
                { value: 'lista', label: 'Lista' },
                { value: 'cronograma', label: 'Cronograma' },
                { value: 'tablero', label: 'Tablero' },
              ]}
              value={view}
              onChange={setView}
            />
          )}
        </Group>
        <Group gap="sm" align="flex-end">
          {p.acciones.length > 0 && view !== 'tablero' && (
            <Select
              label="Condición"
              placeholder="Todas"
              clearable
              w={180}
              data={withoutReview(CONDITION_OPTIONS, review || condition === 'en_revision')}
              value={condition}
              onChange={setCondition}
            />
          )}
          {p.reprogramable && p.acciones.length > 0 && view !== 'tablero' && (
            <Button
              variant="default"
              disabled={rescheduleTargets(shown).targets.length === 0}
              onClick={() => setRescheduling(true)}
            >
              Reprogramar
            </Button>
          )}
          {p.acciones_creables && <Button onClick={() => setEditing('new')}>Nueva acción</Button>}
        </Group>
      </Group>

      {p.acciones.length === 0 ? (
        <Text c="dimmed">El plan aún no tiene acciones.</Text>
      ) : view === 'tablero' ? (
        <Suspense fallback={<Loader aria-label="Cargando el tablero" />}>
          <PlanDashboard plan={p} onOpen={(a) => setViewing(a.id)} />
        </Suspense>
      ) : shown.length === 0 ? (
        <Text c="dimmed">Ninguna acción tiene esa condición.</Text>
      ) : view === 'cronograma' ? (
        <PlanGantt actions={shown} hoyPlanta={p.hoy_planta} onOpen={(a) => setViewing(a.id)} />
      ) : (
        <>
          <ActionTable actions={shown} onOpen={(a) => setViewing(a.id)} />
          <Stack hiddenFrom="md" gap="sm">
            {shown.map((a) => (
              <ActionCard key={a.id} action={a} onOpen={() => setViewing(a.id)} />
            ))}
          </Stack>
        </>
      )}

      <Modal
        opened={viewed !== null}
        onClose={() => setViewing(null)}
        title={viewed ? `Acción n.º ${viewed.seq}` : ''}
        size="lg"
        fullScreen={fullScreen}
      >
        {viewed && (
          <ActionDetail
            action={viewed}
            onEdit={() => {
              setViewing(null)
              setEditing(viewed.id)
            }}
          />
        )}
      </Modal>

      <Modal
        opened={editing !== null}
        onClose={() => setEditing(null)}
        title={editing === 'new' ? 'Nueva acción' : `Editar acción n.º ${edited?.seq ?? ''}`}
        size="lg"
        fullScreen={fullScreen}
      >
        {editing !== null && (editing === 'new' || edited) && (
          <ActionForm
            key={editing}
            planId={p.id}
            action={editing === 'new' ? null : edited}
            responsibleRequired={p.responsable_obligatorio}
            planEnd={p.fecha_fin}
            onDone={() => setEditing(null)}
          />
        )}
      </Modal>

      <RescheduleModal
        planId={p.id}
        planEnd={p.fecha_fin}
        shown={shown}
        opened={rescheduling}
        onClose={() => setRescheduling(false)}
      />

      <Modal opened={editingPlan} onClose={() => setEditingPlan(false)} title="Editar plan" fullScreen={fullScreen}>
        {editingPlan && <PlanForm plan={p} onDone={() => setEditingPlan(false)} />}
      </Modal>
    </Stack>
  )
}
