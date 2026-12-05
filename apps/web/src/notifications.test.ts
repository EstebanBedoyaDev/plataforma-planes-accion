import { describe, expect, it } from 'vitest'

import {
  badgeText,
  type NotificationItem,
  notificationContext,
  notificationText,
  notificationTitle,
  timeAgo,
  UNAVAILABLE,
} from './notifications'

function item(over: Partial<NotificationItem> = {}): NotificationItem {
  return {
    id: 1,
    tipo: 'por_vencer',
    creado: '2026-10-11T14:00:00Z',
    leido: false,
    disponible: true,
    enlace: '/planes/3?accion=7',
    plan_id: 3,
    accion_id: 7,
    departamento: 'Departamento SSO',
    plan_titulo: 'Plan SSO',
    seq: 4,
    fecha_limite: '2026-10-26',
    texto_accion: 'Actualizar la matriz',
    cantidad: null,
    ...over,
  }
}

describe('campana', () => {
  it('etiqueta de cada tipo y códigos desconocidos legibles', () => {
    expect(notificationTitle(item())).toBe('Por vencer')
    expect(notificationTitle(item({ tipo: 'por_revisar' }))).toBe('Evidencia por revisar')
    expect(notificationTitle(item({ tipo: 'tipo_nuevo' }))).toBe('tipo nuevo')
  })

  it('contexto con departamento, plan, N.º y fecha dd/mm/aaaa', () => {
    expect(notificationContext(item())).toBe('Departamento SSO · Plan SSO · N.º 4 · vence 26/10/2026')
    expect(notificationContext(item({ tipo: 'asignadas_plan', seq: null, fecha_limite: null, cantidad: 2 }))).toBe(
      'Departamento SSO · Plan SSO · 2 acciones',
    )
    expect(notificationContext(item({ tipo: 'resumen_planta' }))).toBe('Ver indicadores')
  })

  it('reprogramadas en bloque: cuántas y la fecha nueva, sin el texto de ninguna', () => {
    const bulk = item({ tipo: 'fechas_cambiadas', seq: null, fecha_limite: '2027-01-22', cantidad: 3 })
    expect(notificationTitle(bulk)).toBe('Fechas límite reprogramadas')
    expect(notificationContext(bulk)).toBe('Departamento SSO · Plan SSO · 3 acciones · nueva fecha 22/01/2027')
    expect(notificationText(bulk)).toBeNull()
  })

  it('sin acceso: "Acción no disponible", nada del plan ni de la acción', () => {
    const hidden = item({ disponible: false, departamento: null, plan_titulo: null, seq: null, texto_accion: null })
    expect(notificationContext(hidden)).toBe(UNAVAILABLE)
    expect(notificationText(hidden)).toBe(UNAVAILABLE)
    expect(notificationText(item())).toBe('Actualizar la matriz')
    expect(notificationText(item({ tipo: 'resumen_departamento' }))).toBeNull()
  })

  it('contador y tiempo relativo', () => {
    expect(badgeText(0)).toBe('0')
    expect(badgeText(99)).toBe('99')
    expect(badgeText(150)).toBe('99+')
    const now = Date.parse('2026-10-11T14:00:00Z')
    expect(timeAgo('2026-10-11T14:00:00Z', now)).toBe('ahora')
    expect(timeAgo('2026-10-11T13:55:00Z', now)).toBe('hace 5 min')
    expect(timeAgo('2026-10-11T11:00:00Z', now)).toBe('hace 3 h')
    expect(timeAgo('2026-10-10T14:00:00Z', now)).toBe('hace 1 día')
    expect(timeAgo('2026-10-08T14:00:00Z', now)).toBe('hace 3 días')
  })
})
