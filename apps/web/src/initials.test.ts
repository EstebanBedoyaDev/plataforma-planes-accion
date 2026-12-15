import { describe, expect, it } from 'vitest'

import { initials } from './initials'

describe('iniciales del avatar', () => {
  it.each([
    ['Coordinación titular (prueba)', 'CT'],
    ['Jefatura de RH (prueba)', 'JR'],
    ['ana maría lópez', 'AM'],
    ['Óscar', 'Ó'],
    ['  Responsable 1 SSO  ', 'R1'],
    ['(prueba)', '?'],
    ['', '?'],
  ])('%s → %s', (name, expected) => {
    expect(initials(name)).toBe(expected)
  })
})
