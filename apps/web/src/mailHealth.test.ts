import { describe, expect, it } from 'vitest'

import { mailAlertText } from './mailHealth'

describe('mailAlertText', () => {
  it('arma el texto con la fecha y hora de la planta y el conteo', () => {
    expect(mailAlertText({ alerta: true, desde: '2026-11-30T08:05', pendientes: 12 })).toBe(
      'Los correos no están saliendo desde 30/11/2026 08:05: 12 pendientes',
    )
  })

  it('singular con un pendiente', () => {
    expect(mailAlertText({ alerta: true, desde: '2026-12-01T23:59', pendientes: 1 })).toBe(
      'Los correos no están saliendo desde 01/12/2026 23:59: 1 pendiente',
    )
  })

  it('sin alerta, sin datos o con fecha inválida no muestra nada', () => {
    expect(mailAlertText(undefined)).toBeNull()
    expect(mailAlertText({ alerta: false, desde: null, pendientes: 0 })).toBeNull()
    expect(mailAlertText({ alerta: true, desde: 'ayer', pendientes: 3 })).toBeNull()
  })
})
