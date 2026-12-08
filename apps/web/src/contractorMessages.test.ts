import { describe, expect, it } from 'vitest'

import { mailtoLink, type MessageTarget, normalizePhone, requestMessage, whatsappLink } from './contractorMessages'

const T: MessageTarget = {
  nombre: 'Servicios Ficticios',
  contacto: 'Persona Ficticia',
  telefono: '5555-0000',
  correo: 'contacto@example.com',
  faltantes: ['Patente de comercio', 'Plan de emergencias'],
  codigo_pais: '502',
}

describe('normalizePhone', () => {
  it.each([
    ['5555-0000', '50255550000'],
    ['5555 0000', '50255550000'],
    ['(502) 5555-0000', '50255550000'],
    ['+502 5555 0000', '50255550000'],
    ['00502 5555 0000', '50255550000'],
    ['+1 (305) 555-0100', '13055550100'],
    ['5555-0000 / 4444-1111', '50255550000'],
    ['5555-0000, 4444-1111', '50255550000'],
    ['5555-0000 y 4444-1111', '50255550000'],
  ])('%s → %s', (raw, out) => {
    expect(normalizePhone(raw, '502')).toBe(out)
  })

  it.each([null, '', 'sin teléfono', '555-000', '1234567890'])('%s no sirve', (raw) => {
    expect(normalizePhone(raw, '502')).toBeNull()
  })

  it('usa el código de país configurado', () => {
    expect(normalizePhone('7777-8888', '503')).toBe('50377778888')
  })
})

describe('mensaje', () => {
  it('saluda al contacto y lista lo que falta', () => {
    expect(requestMessage(T)).toBe(
      'Hola, Persona Ficticia:\n\nPara completar el alta de Servicios Ficticios como proveedor RSPO nos faltan ' +
        'estos documentos:\n- Patente de comercio\n- Plan de emergencias\n\nPuede enviarlos por este mismo medio. ¡Gracias!',
    )
  })

  it('sin contacto, saludo genérico', () => {
    expect(requestMessage({ ...T, contacto: '  ' }).startsWith('Hola:\n')).toBe(true)
  })
})

describe('enlaces', () => {
  it('WhatsApp con el número normalizado y el texto codificado', () => {
    const link = whatsappLink(T)!
    expect(link.startsWith('https://wa.me/50255550000?text=')).toBe(true)
    expect(decodeURIComponent(link.split('text=')[1])).toBe(requestMessage(T))
  })

  it('correo con asunto y cuerpo', () => {
    const url = new URL(mailtoLink(T)!)
    expect(url.protocol).toBe('mailto:')
    expect(url.pathname).toBe('contacto@example.com')
    expect(url.searchParams.get('subject')).toBe('Documentos pendientes para el alta de Servicios Ficticios')
    expect(url.searchParams.get('body')).toBe(requestMessage(T).replace(/\n/g, '\r\n'))
  })

  it('sin teléfono, sin correo o sin faltantes: sin botón', () => {
    expect(whatsappLink({ ...T, telefono: null })).toBeNull()
    expect(mailtoLink({ ...T, correo: null })).toBeNull()
    expect(whatsappLink({ ...T, faltantes: [] })).toBeNull()
    expect(mailtoLink({ ...T, faltantes: [] })).toBeNull()
  })
})
