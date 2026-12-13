// Etiquetas legibles en español para los códigos internos de la API. Nunca mostrar el código al usuario.
import type { DeptRole, GlobalRole } from './auth'

export const GLOBAL_ROLE_LABEL: Record<GlobalRole, string> = {
  admin: 'Administrador',
  coordinador_planta: 'Aprobador',
  gerencia: 'Gerencia',
  usuario: 'Usuario',
}

export const DEPT_ROLE_LABEL: Record<DeptRole, string> = {
  jefe: 'Jefe de departamento',
  responsable: 'Responsable',
  consulta: 'Consulta',
}

export const PLAN_STATUS_LABEL: Record<string, string> = {
  borrador: 'Borrador',
  activo: 'Activo',
  cerrado: 'Cerrado',
}

export const ACTION_STATUS_LABEL: Record<string, string> = {
  pendiente: 'Pendiente',
  en_progreso: 'En proceso', // así lo llama el cliente (2026-11-29); el código y la API siguen con en_progreso
  en_revision: 'En revisión',
  completada: 'Completada',
  cancelada: 'Cancelada',
}

export const FINDING_TYPE_LABEL: Record<string, string> = {
  nc_mayor: 'NC mayor',
  nc_menor: 'NC menor',
  observacion: 'Observación',
  nc_interna: 'NC interna',
  mejora: 'Mejora',
}

export const PRIORITY_LABEL: Record<string, string> = {
  alta: 'Alta',
  media: 'Media',
  baja: 'Baja',
}

/** Color del estado (lo registra una persona). La condición tiene sus propios colores (CONDITION_COLOR). */
export const ACTION_STATUS_COLOR: Record<string, string> = {
  pendiente: 'gray',
  en_progreso: 'blue',
  en_revision: 'yellow',
  completada: 'verde',
  cancelada: 'dark',
}

export const PLAN_STATUS_COLOR: Record<string, string> = {
  borrador: 'gray',
  activo: 'verde',
  cerrado: 'dark',
}

/** Condición calculada por la API (nunca guardada): fechas + estado + días de aviso del departamento. */
export const CONDITION_LABEL: Record<string, string> = {
  vencida: 'Vencida',
  por_vencer: 'Por vencer',
  al_dia: 'Al día',
  en_revision: 'En revisión',
  cumplida: 'Cumplida',
  cumplida_tarde: 'Cumplida tarde',
  cancelada: 'Cancelada',
}

/** El color acompaña al texto del chip; nunca es la única señal. */
export const CONDITION_COLOR: Record<string, string> = {
  vencida: 'red',
  por_vencer: 'orange',
  al_dia: 'verde',
  en_revision: 'blue',
  cumplida: 'teal',
  cumplida_tarde: 'yellow',
  cancelada: 'gray',
}

/** Orden de urgencia (menor = más urgente) para ordenar listas de acciones. */
export const CONDITION_URGENCY: Record<string, number> = {
  vencida: 0,
  por_vencer: 1,
  en_revision: 2,
  al_dia: 3,
  cumplida_tarde: 4,
  cumplida: 5,
  cancelada: 6,
}

const dias = (n: number) => `${n} ${n === 1 ? 'día' : 'días'}`

/** Texto del chip: "Vencida hace 3 días", "Vence hoy", "Vence en 5 días"; el resto, la etiqueta. */
export function conditionText(condicion: string, diasRestantes: number | null): string {
  if (condicion === 'vencida' && diasRestantes !== null && diasRestantes < 0) {
    return `Vencida hace ${dias(-diasRestantes)}`
  }
  if (condicion === 'por_vencer' && diasRestantes !== null) {
    return diasRestantes === 0 ? 'Vence hoy' : `Vence en ${dias(diasRestantes)}`
  }
  return labelOf(CONDITION_LABEL, condicion)
}

/** Más urgente primero: por condición y, dentro de ella, por días restantes (más atraso primero). */
export function byUrgency(
  a: { condicion: string; dias_restantes: number | null; fecha_limite: string; seq: number },
  b: { condicion: string; dias_restantes: number | null; fecha_limite: string; seq: number },
): number {
  return (
    (CONDITION_URGENCY[a.condicion] ?? 9) - (CONDITION_URGENCY[b.condicion] ?? 9) ||
    a.fecha_limite.localeCompare(b.fecha_limite) ||
    a.seq - b.seq
  )
}

/** Nombres de los meses en minúscula (índice 0 = enero). */
export const MONTHS = [
  'enero',
  'febrero',
  'marzo',
  'abril',
  'mayo',
  'junio',
  'julio',
  'agosto',
  'septiembre',
  'octubre',
  'noviembre',
  'diciembre',
]

/** Fecha de corte de los indicadores: "Al 11 de noviembre de 2026" (hoy en la planta, de la API; sin `Date`). */
export function formatCutoff(iso: string): string {
  const [y, m, d] = iso.split('-').map(Number)
  return `Al ${d} de ${MONTHS[m - 1]} de ${y}`
}

/** Razón 0..1 de la API como porcentaje entero ("67 %"). */
export function formatPct(ratio: number): string {
  return `${Math.round(ratio * 100)} %`
}

/** Cumplimiento y demás razones de la API: «—» sin base (total 0), nunca 0 % ni texto de apoyo (2026-11-29). */
export function formatRatio(ratio: number | null): string {
  return ratio === null ? '—' : formatPct(ratio)
}

/** Nombre del botón de un cambio de estado de la acción. Cuáles se ofrecen lo decide la API: `markDone` es su
 * `pide_cumplimiento` y `evidences`, `funciones.evidencias` de `/auth/me`. */
export function transitionLabel(
  from: string,
  to: string,
  { markDone = false, evidences = true }: { markDone?: boolean; evidences?: boolean } = {},
): string {
  if (to === 'cancelada') return 'Cancelar acción'
  if (to === 'completada') return markDone ? 'Marcar cumplida' : 'Aprobar'
  if (to === 'en_revision') return 'Enviar a revisión'
  if (from === 'en_revision' && to === 'en_progreso') return evidences ? 'Rechazar' : 'Devolver'
  if (from === 'completada' && to === 'en_progreso') return 'Reabrir'
  if (from === 'cancelada' && to === 'pendiente') return 'Reactivar'
  if (from === 'pendiente' && to === 'en_progreso') return 'Iniciar'
  if (from === 'en_progreso' && to === 'pendiente') return 'Volver a pendiente'
  return labelOf(ACTION_STATUS_LABEL, to)
}

/** Botones de transición que son de riesgo (rojo). */
export function isDestructiveTransition(from: string, to: string): boolean {
  return to === 'cancelada' || (from === 'en_revision' && to === 'en_progreso')
}

export function planTransitionLabel(from: string, to: string): string {
  if (to === 'cerrado') return 'Cerrar plan'
  if (from === 'cerrado' && to === 'activo') return 'Reabrir plan'
  if (to === 'activo') return 'Activar plan'
  return labelOf(PLAN_STATUS_LABEL, to)
}

/** Fecha ISO (AAAA-MM-DD) en formato local dd/mm/aaaa, sin pasar por `Date` (evita corrimientos de zona). */
export function formatDate(iso: string | null): string {
  if (!iso) return '—'
  const [y, m, d] = iso.split('-')
  return `${d}/${m}/${y}`
}

/** Para códigos que la UI no conoce (p. ej. un rol nuevo en la API): legible, sin guiones bajos. */
export function labelOf(map: Record<string, string>, code: string): string {
  return map[code] ?? code.replaceAll('_', ' ')
}

export interface UserStatusInfo {
  label: string
  color: string
}

export function userStatus(u: { activo: boolean; invitacion_pendiente: boolean }): UserStatusInfo {
  if (!u.activo) return { label: 'Inactivo', color: 'gray' }
  if (u.invitacion_pendiente) return { label: 'Invitación pendiente', color: 'yellow' }
  return { label: 'Activo', color: 'verde' }
}

/** Tableros separados por tipo de departamento (rediseño, 2026-11-29). */
export const DASHBOARD_TITLE: Record<'areas' | 'infraestructura', string> = {
  areas: 'Indicadores – Áreas',
  infraestructura: 'Indicadores – Infraestructura',
}

export const DEPARTMENT_KIND_LABEL: Record<string, string> = {
  areas: 'Áreas',
  infraestructura: 'Infraestructura',
  contratistas: 'Compromisos de contratistas',
}

/** Perfil de columnas que detectó el importador (reglas-negocio §9). */
export const IMPORT_PROFILE_LABEL: Record<string, string> = {
  hallazgo_accion: 'Hallazgo → acción (formato de RH)',
  accion_evidencia: 'Acción → evidencia (formato de SSO)',
  infraestructura: 'Formato de Infraestructura',
}

/** Revisión de una evidencia (reglas-negocio §2.4). */
export const REVIEW_STATUS_LABEL: Record<string, string> = {
  pendiente: 'Pendiente de revisión',
  aprobada: 'Aprobada',
  rechazada: 'Rechazada',
}

export const REVIEW_STATUS_COLOR: Record<string, string> = {
  pendiente: 'yellow',
  aprobada: 'verde',
  rechazada: 'red',
}

/** Tamaño de archivo legible: "850 KB", "2,4 MB". */
export function formatSize(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`
  return `${(bytes / (1024 * 1024)).toLocaleString('es', { maximumFractionDigits: 1 })} MB`
}

/** Tipos de aviso de la campana (reglas-negocio §5). */
export const NOTIFICATION_KIND_LABEL: Record<string, string> = {
  asignada: 'Acción asignada',
  asignadas_plan: 'Acciones asignadas',
  fecha_cambiada: 'Fecha límite cambiada',
  fechas_cambiadas: 'Fechas límite reprogramadas',
  por_revisar: 'Evidencia por revisar',
  rechazada: 'Evidencia rechazada',
  aprobada: 'Acción aprobada',
  por_vencer: 'Por vencer',
  faltan_3: 'Vence en pocos días',
  vence_hoy: 'Vence hoy',
  vencida: 'Vencida',
  vencida_recordatorio: 'Sigue vencida',
  resumen_departamento: 'Resumen semanal del departamento',
  resumen_planta: 'Resumen semanal de la planta',
  contratistas_por_revisar: 'Documentos de contratistas por revisar',
  contratista_rechazado: 'Documento de contratista rechazado',
  contrato_por_vencer: 'Contrato de contratista por vencer',
  contrato_vence_hoy: 'Contrato de contratista vence hoy',
  documento_por_vencer: 'Documento de contratista por vencer',
}

/** Contratistas (reglas-negocio §11). */
export const CONTRACTOR_CATEGORY_LABEL: Record<string, string> = {
  transporte_fruta: 'Transporte de Fruta',
  transporte_aceite: 'Transporte de Aceite',
  transporte_personal: 'Transporte de Personal',
  maquinaria: 'Maquinaria',
  comedores: 'Comedores',
  seguridad: 'Seguridad',
  riego: 'Riego',
}

export const CONTRACTOR_TOPIC_LABEL: Record<string, string> = {
  legal: 'Legal',
  laboral: 'Laboral',
  sso: 'SSO',
  ambiental: 'Ambiental',
  trazabilidad: 'Trazabilidad',
}

/** Secciones del cuestionario que revisa cada tema. */
export const CONTRACTOR_TOPIC_SECTIONS: Record<string, string> = {
  legal: 'Secciones 1 y 6: documentos legales y declaración firmada',
  laboral: 'Sección 2: políticas laborales',
  sso: 'Sección 3: seguridad y salud ocupacional',
  ambiental: 'Sección 4: ambiente',
  trazabilidad: 'Sección 5: trazabilidad (solo cadena de suministro o cultivo/extractora)',
}

export const CONTRACTOR_SCOPE_LABEL: Record<string, string> = {
  cultivo_extractora: 'Cultivo o extractora',
  cadena_suministro: 'Cadena de suministro',
  servicio_general: 'Servicio general',
}

export const CONTRACTOR_RISK_LABEL: Record<string, string> = {
  medio: 'Medio',
  alto: 'Alto',
  critico: 'Crítico',
}

/** Estado calculado del contratista (§11.6). */
export const CONTRACTOR_STATUS_LABEL: Record<string, string> = {
  pendiente: 'Pendiente',
  con_compromisos: 'Con compromisos',
  completo: 'Completo',
}

export const CONTRACTOR_STATUS_COLOR: Record<string, string> = {
  pendiente: 'yellow',
  con_compromisos: 'blue',
  completo: 'green',
}

export const CONTRACTOR_ANSWER_LABEL: Record<string, string> = {
  si: 'Sí',
  no: 'No lo tiene',
  na: 'No aplica',
}

/** Filtro del cuestionario en la ficha (`QuestionnaireView` de contractors.ts). */
export const QUESTIONNAIRE_VIEW_LABEL: Record<string, string> = {
  falta: 'Lo que falta',
  por_revisar: 'Por revisar',
  todo: 'Todo',
}

/** Chip de cada requisito: el estado de su último envío, o si aplica. */
export const REQUIREMENT_CHIP_LABEL: Record<string, string> = {
  sin_respuesta: 'Sin respuesta',
  por_revisar: 'Por revisar',
  aceptado: 'Chequeado',
  rechazado: 'Rechazado',
  reemplazada: 'Reemplazado',
  reabierta: 'Reabierto',
  retirada: 'Retirado',
  vencido: 'Vencido',
  no_aplica: 'No aplica',
  sin_determinar: 'Falta un dato de la ficha',
}

/** «Vence el» de un documento aceptado (etapa 2, 2026-12-08). Colores con significado, no de marca. */
export const EXPIRY_LABEL: Record<string, string> = { vence_pronto: 'Vence pronto', vencido: 'Vencido' }
export const EXPIRY_COLOR: Record<string, string> = { vence_pronto: 'orange', vencido: 'red' }

export const REQUIREMENT_CHIP_COLOR: Record<string, string> = {
  sin_respuesta: 'gray',
  por_revisar: 'yellow',
  aceptado: 'green',
  rechazado: 'red',
  reemplazada: 'gray',
  reabierta: 'red',
  retirada: 'gray',
  vencido: 'red',
  no_aplica: 'gray',
  sin_determinar: 'orange',
}
