import { describe, expect, it } from 'vitest'

import {
  completionBody,
  NOTE_MAX,
  offersMarkDone,
  progressMax,
  showReview,
  splitTransitions,
  wantsMarkDone,
  withoutReview,
} from './completion'
import { transitionLabel } from './labels'

const opt = (destino: string, pide_cumplimiento = false) => ({
  destino: destino as never,
  comentario_obligatorio: false,
  pide_cumplimiento,
})

describe('marcar cumplida', () => {
  const coord = { transiciones_disponibles: [opt('completada', true), opt('cancelada')] }
  const resp = { transiciones_disponibles: [opt('pendiente')] }
  const oldApprove = { transiciones_disponibles: [opt('completada', false)] }

  it('solo si la API ofrece marcar cumplida', () => {
    expect(offersMarkDone(coord)).toBe(true)
    expect(offersMarkDone(resp)).toBe(false)
    expect(offersMarkDone(oldApprove)).toBe(false) // aprobar evidencia (flujo anterior): sin fecha ni nota
  })

  it('el avance llega a 99 % salvo para quien puede marcarla cumplida', () => {
    expect(progressMax(resp)).toBe(99)
    expect(progressMax(oldApprove)).toBe(99)
    expect(progressMax(coord)).toBe(100)
    expect(progressMax(resp, true)).toBe(100) // evidencias encendidas: como antes
  })

  it('llevar el avance a 100 % abre «Marcar cumplida»', () => {
    expect(wantsMarkDone(coord, 100)).toBe(true)
    expect(wantsMarkDone(coord, 99)).toBe(false)
    expect(wantsMarkDone(resp, 100)).toBe(false)
  })

  it('cuerpo: fecha y nota solo si se indicaron (sin fecha, la API usa hoy en la planta)', () => {
    expect(completionBody('', '   ')).toEqual({})
    expect(completionBody('2026-10-09', '  Confirmado por correo ')).toEqual({
      fecha_cumplimiento: '2026-10-09',
      nota: 'Confirmado por correo',
    })
    expect(NOTE_MAX).toBe(500)
  })

  it('etiquetas', () => {
    expect(transitionLabel('en_progreso', 'completada', { markDone: true })).toBe('Marcar cumplida')
    expect(transitionLabel('en_revision', 'completada', { markDone: true })).toBe('Marcar cumplida')
    expect(transitionLabel('en_revision', 'completada')).toBe('Aprobar')
    expect(transitionLabel('en_revision', 'en_progreso', { evidences: false })).toBe('Devolver')
    expect(transitionLabel('en_revision', 'en_progreso', { evidences: true })).toBe('Rechazar')
    expect(transitionLabel('completada', 'en_progreso', { evidences: false })).toBe('Reabrir')
  })
})

describe('botones de la fila', () => {
  it('solo la acción principal a la vista; el resto al menú', () => {
    const coord = [opt('completada', true), opt('cancelada')]
    expect(splitTransitions('en_progreso', coord)).toEqual({ primary: coord[0], rest: [coord[1]] })
    const done = [opt('en_progreso')]
    expect(splitTransitions('completada', done)).toEqual({ primary: done[0], rest: [] }) // Reabrir
    const cancelled = [opt('pendiente')]
    expect(splitTransitions('cancelada', cancelled)).toEqual({ primary: null, rest: cancelled }) // Reactivar al menú
    const resp = [opt('en_progreso')]
    expect(splitTransitions('pendiente', resp)).toEqual({ primary: null, rest: resp }) // Iniciar al menú
    expect(splitTransitions('en_progreso', [])).toEqual({ primary: null, rest: [] })
  })
})

describe('«En revisión» con las evidencias apagadas', () => {
  it('se muestra con evidencias encendidas o si queda alguna', () => {
    expect(showReview(true, 0)).toBe(true)
    expect(showReview(false, 0, 0)).toBe(false)
    expect(showReview(false, 0, 2)).toBe(true)
  })

  it('quita la opción de los filtros', () => {
    const options = [
      { value: 'pendiente', label: 'Pendiente' },
      { value: 'en_revision', label: 'En revisión' },
    ]
    expect(withoutReview(options, true)).toEqual(options)
    expect(withoutReview(options, false)).toEqual([{ value: 'pendiente', label: 'Pendiente' }])
  })
})
