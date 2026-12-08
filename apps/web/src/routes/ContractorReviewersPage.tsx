import { Alert, Anchor, Card, Group, Loader, MultiSelect, Select, SimpleGrid, Stack, Text, Title } from '@mantine/core'
import { Link, useOutletContext } from 'react-router'

import type { ContractorTopic, Me } from '../auth'
import { ErrorAlert } from '../components/ConflictDetails'
import { NoAccess } from '../components/NoAccess'
import {
  type ReviewersOverview,
  TOPICS,
  useCommitmentsResponsible,
  useSetCommitmentsResponsible,
  useSetTopicReviewers,
  useTopicReviewers,
} from '../contractors'
import { CONTRACTOR_TOPIC_LABEL, CONTRACTOR_TOPIC_SECTIONS } from '../labels'

function TopicCard({ data, topic }: { data: ReviewersOverview; topic: ContractorTopic }) {
  const save = useSetTopicReviewers()
  const row = data.temas.find((t) => t.tema === topic)
  const assigned = row?.revisores ?? []
  // Quien ya está asignado sigue como opción aunque haya dejado de ser elegible
  const people = new Map([...data.candidatos, ...assigned].map((p) => [p.id, p.nombre]))
  const options = [...people].map(([id, nombre]) => ({ value: String(id), label: nombre }))

  return (
    <Card withBorder padding="md" radius="md">
      <Stack gap="xs">
        <Text fw={600}>{CONTRACTOR_TOPIC_LABEL[topic]}</Text>
        <Text size="xs" c="dimmed">
          {CONTRACTOR_TOPIC_SECTIONS[topic]}
        </Text>
        <MultiSelect
          aria-label={`Revisores de ${CONTRACTOR_TOPIC_LABEL[topic]}`}
          placeholder={assigned.length ? undefined : 'Sin revisores: solo los Aprobadores'}
          data={options}
          value={assigned.map((p) => String(p.id))}
          searchable
          disabled={save.isPending}
          onChange={(ids) => save.mutate({ tema: topic, usuarios: ids.map(Number) })}
        />
        {row?.sin_revisor && (
          <Alert color="orange" variant="light" p="xs">
            <Text size="sm">Este tema no tiene revisor: lo revisa el Aprobador.</Text>
          </Alert>
        )}
        <ErrorAlert error={save.error} title="No se pudo guardar" />
      </Stack>
    </Card>
  )
}

/** La gestora que recibe las acciones del plan «Compromisos de contratistas» (§11.10). Al elegirla, la plataforma crea
 * el departamento y el plan si faltan y le pasa las acciones abiertas. */
function CommitmentsCard() {
  const query = useCommitmentsResponsible()
  const save = useSetCommitmentsResponsible()
  const data = query.data
  const people = new Map(
    [...(data?.candidatos ?? []), ...(data?.responsable ? [data.responsable] : [])].map((p) => [p.id, p.nombre]),
  )
  return (
    <Card withBorder padding="md" radius="md">
      <Stack gap="xs">
        <Text fw={600}>Responsable de los compromisos</Text>
        <Text size="xs" c="dimmed">
          Cada «No» aceptado es una acción del plan «Compromisos de contratistas», a nombre de esta persona. Se cierra
          sola cuando se acepta el documento. No cuenta en los indicadores ni en el inicio.
        </Text>
        <ErrorAlert error={query.error} />
        <Select
          aria-label="Responsable de los compromisos"
          placeholder="Elige una gestora de contratistas"
          data={[...people].map(([id, nombre]) => ({ value: String(id), label: nombre }))}
          value={data?.responsable ? String(data.responsable.id) : null}
          disabled={!data || save.isPending}
          clearable
          onChange={(v) => save.mutate(v ? Number(v) : null)}
          maw={360}
        />
        {data && !data.responsable && (
          <Alert color="orange" variant="light" p="xs">
            <Text size="sm">Sin responsable: las acciones de compromiso nacen «Sin responsable».</Text>
          </Alert>
        )}
        {data?.plan_id && (
          <Anchor component={Link} to={`/planes/${data.plan_id}`} size="sm">
            Ver el plan de compromisos
          </Anchor>
        )}
        <ErrorAlert error={save.error} title="No se pudo guardar" />
      </Stack>
    </Card>
  )
}

/** Quién revisa cada tema del cuestionario (reglas-negocio §11). Los Aprobadores revisan todos. */
export default function ContractorReviewersPage() {
  const me = useOutletContext<Me>()
  const query = useTopicReviewers(me.permisos.gestionar_revisores)
  if (!me.permisos.gestionar_revisores) return <NoAccess />

  return (
    <Stack gap="md">
      <Anchor component={Link} to="/contratistas" size="sm">
        ← Contratistas
      </Anchor>
      <Title order={1} size="h2">
        Revisores por tema
      </Title>
      <Text size="sm" c="dimmed">
        Se puede asignar a quien tiene la marca «Revisor de contratistas» (en Usuarios) o es Aprobador. Los Aprobadores
        revisan cualquier tema aunque no estén asignados. Nadie acepta ni rechaza lo que subió.
      </Text>
      {query.isLoading && <Loader aria-label="Cargando" />}
      <ErrorAlert error={query.error} />
      {query.data && (
        <>
          {query.data.candidatos.length === 0 && (
            <Group>
              <Text size="sm">Aún no hay usuarios con la marca de revisor.</Text>
            </Group>
          )}
          <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }} spacing="sm">
            {TOPICS.map((t) => (
              <TopicCard key={t} data={query.data} topic={t} />
            ))}
          </SimpleGrid>
          <CommitmentsCard />
        </>
      )}
    </Stack>
  )
}
