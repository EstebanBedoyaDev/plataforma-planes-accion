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

/** Enlace de WhatsApp o null (sin teléfono válido o sin nada que pedir). */
export function whatsappLink(t: MessageTarget): string | null {
  const phone = normalizePhone(t.telefono, t.codigo_pais)
  if (!phone || !t.faltantes.length) return null
  return `https://wa.me/${phone}?text=${encodeURIComponent(requestMessage(t))}`
}

/** Enlace mailto: o null (sin correo o sin nada que pedir). Asunto y cuerpo codificados (RFC 6068). */
export function mailtoLink(t: MessageTarget): string | null {
  const to = t.correo?.trim()
  if (!to || !t.faltantes.length) return null
  const subject = `Documentos pendientes para el alta de ${t.nombre}`
  const body = requestMessage(t).replace(/\n/g, '\r\n')
  return `mailto:${encodeURIComponent(to).replace('%40', '@')}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`
}
