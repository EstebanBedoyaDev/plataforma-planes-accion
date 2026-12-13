// Pedir documentos al contratista (reglas-negocio §11.7): un clic abre WhatsApp o el correo con el mensaje armado.
// Puro (sin React ni red): lo prueba contractorMessages.test.ts. La plataforma no envía nada: lo envía la gestora.

/** Lo que necesita el mensaje (subconjunto de la ficha). */
export interface MessageTarget {
  nombre: string
  contacto: string | null
  telefono: string | null
  correo: string | null
  faltantes: string[]
  codigo_pais: string
}

const LOCAL_DIGITS = 8

/**
 * Número para wa.me (solo dígitos, con código de país) o null si no sirve.
 * - Varios teléfonos («5555-0000 / 4444-1111», «…, …», «… y …»): el primero.
 * - 8 dígitos: número local, se antepone el código de país.
 * - Con «+» o «00» delante, o que ya empieza con el código y trae 8 dígitos más: se respeta tal cual.
 */
export function normalizePhone(raw: string | null, countryCode: string): string | null {
  if (!raw) return null
  const first = raw.split(/\s*(?:[/,;|]|\sy\s|\so\s)\s*/i)[0].trim()
  const plus = first.startsWith('+')
  let digits = first.replace(/\D/g, '')
  if (!plus && digits.startsWith('00')) digits = digits.slice(2)
  else if (!plus && digits.length === LOCAL_DIGITS) digits = countryCode + digits
  else if (!plus && !(digits.startsWith(countryCode) && digits.length === countryCode.length + LOCAL_DIGITS))
    return null
  return digits.length >= LOCAL_DIGITS + 1 && digits.length <= 15 ? digits : null
}

function greeting(t: MessageTarget): string {
  return t.contacto?.trim() ? `Hola, ${t.contacto.trim()}:` : 'Hola:'
}

/** Texto del mensaje: saludo, empresa y la lista de lo que falta. Sin datos de nadie más. */
export function requestMessage(t: MessageTarget): string {
  const lines = [
    greeting(t),
    '',
    `Para completar el alta de ${t.nombre} como proveedor RSPO nos faltan estos documentos:`,
    ...t.faltantes.map((f) => `- ${f}`),
    '',
    'Puede enviarlos por este mismo medio. ¡Gracias!',
  ]
  return lines.join('\n')
}

/** Texto para pedir un solo documento (fase 11): saludo, empresa y ese documento, sin la lista completa. */
export function requestOneMessage(t: MessageTarget, documento: string): string {
  const lines = [
    greeting(t),
    '',
    `Para completar el alta de ${t.nombre} como proveedor RSPO nos falta este documento: ${documento}.`,
    '',
    'Puede enviarlo por este mismo medio. ¡Gracias!',
  ]
  return lines.join('\n')
}

function waLink(t: MessageTarget, text: string): string | null {
  const phone = normalizePhone(t.telefono, t.codigo_pais)
  return phone ? `https://wa.me/${phone}?text=${encodeURIComponent(text)}` : null
}

function mailLink(t: MessageTarget, subject: string, text: string): string | null {
  const to = t.correo?.trim()
  if (!to) return null
  const body = text.replace(/\n/g, '\r\n')
  return `mailto:${encodeURIComponent(to).replace('%40', '@')}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`
}

/** Enlace de WhatsApp o null (sin teléfono válido o sin nada que pedir). */
export function whatsappLink(t: MessageTarget): string | null {
  return t.faltantes.length ? waLink(t, requestMessage(t)) : null
}

/** Enlace mailto: o null (sin correo o sin nada que pedir). Asunto y cuerpo codificados (RFC 6068). */
export function mailtoLink(t: MessageTarget): string | null {
  return t.faltantes.length ? mailLink(t, `Documentos pendientes para el alta de ${t.nombre}`, requestMessage(t)) : null
}

/** WhatsApp para pedir solo `documento` (nombre corto del requisito), o null sin teléfono válido. */
export function whatsappLinkFor(t: MessageTarget, documento: string): string | null {
  return documento.trim() ? waLink(t, requestOneMessage(t, documento.trim())) : null
}

/** Correo para pedir solo `documento`, o null sin correo. */
export function mailtoLinkFor(t: MessageTarget, documento: string): string | null {
  const d = documento.trim()
  return d ? mailLink(t, `Documento pendiente: ${d} — ${t.nombre}`, requestOneMessage(t, d)) : null
}

/** Estados de un requisito que se piden al contratista (los mismos de «Pedir documentos», §11.7): sin respuesta,
 * rechazado, reabierto o vencido. «Por revisar», aceptado o que no aplica, no. */
export const REQUESTABLE = ['sin_respuesta', 'rechazado', 'reabierta', 'vencido'] as const

export function isRequestable(chip: string): boolean {
  return (REQUESTABLE as readonly string[]).includes(chip)
}
