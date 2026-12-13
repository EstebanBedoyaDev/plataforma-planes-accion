import { describe, expect, it } from 'vitest'

import {
  type Contractor,
  type ContractorListItem,
  contractorChanges,
  countByCategory,
  filterContractors,
  nextInboxId,
  type Requirement,
  requirementChip,
  defaultQuestionnaireView,
  filterQuestionnaire,
  type QuestionnaireSection,
  questionnaireViewCounts,
  importNotice,
  summaryCards,
  commitmentsText,
} from './contractors'

function item(over: Partial<ContractorListItem>): ContractorListItem {
  return {
    id: 1,
    nombre: 'Empresa',
    categorias: ['maquinaria'],
    contacto: null,
    telefono: null,
    correo: null,
    finca: null,
    area_usuaria: null,
    servicio: null,
    activo: true,
    estado: 'pendiente',
    chequeados: 0,
    aplicables: 29,
    documentos_por_vencer: 0,
    documentos_vencidos: 0,
    ...over,
  }
}

const LIST = [
  item({ id: 1, nombre: 'Transportes Quimérico', categorias: ['transporte_fruta'], contacto: 'Ana Gómez' }),
  item({ id: 2, nombre: 'Maquinaria y Riego', categorias: ['maquinaria', 'riego'], finca: 'Finca Ñandú' }),
  item({ id: 3, nombre: 'Comedor Central', categorias: ['comedores'], servicio: 'Alimentación' }),
]

describe('filterContractors', () => {
  it('filtra por pestaña (uno con dos categorías sale en las dos)', () => {
    expect(filterContractors(LIST, 'riego', '').map((c) => c.id)).toEqual([2])
    expect(filterContractors(LIST, 'maquinaria', '').map((c) => c.id)).toEqual([2])
    expect(filterContractors(LIST, 'todas', '').map((c) => c.id)).toEqual([3, 2, 1])
  })

  it('busca sin tildes ni mayúsculas en varios campos, con todas las palabras', () => {
    expect(filterContractors(LIST, 'todas', 'quimerico').map((c) => c.id)).toEqual([1])
    expect(filterContractors(LIST, 'todas', 'gomez transportes').map((c) => c.id)).toEqual([1])
    expect(filterContractors(LIST, 'todas', 'NANDU').map((c) => c.id)).toEqual([2])
    expect(filterContractors(LIST, 'todas', 'alimentacion').map((c) => c.id)).toEqual([3])
    expect(filterContractors(LIST, 'todas', 'quimerico riego')).toEqual([])
  })
})

describe('countByCategory', () => {
  it('cuenta por categoría y en ambas para quien tiene dos', () => {
    const counts = countByCategory(LIST)
    expect(counts.maquinaria).toBe(1)
    expect(counts.riego).toBe(1)
    expect(counts.seguridad).toBe(0)
  })
})

describe('contractorChanges', () => {
  const before = {
    ...item({ nombre: 'Empresa', finca: 'Uno', categorias: ['riego', 'maquinaria'] }),
    trabajadores_asignados: 9,
  } as Contractor

  it('envía solo lo que cambió; texto vacío vacía el dato', () => {
    expect(
      contractorChanges(before, {
        nombre: ' Empresa ',
        finca: '',
        trabajadores_asignados: 9,
        categorias: ['maquinaria', 'riego'],
      }),
    ).toEqual({ finca: null })
  })

  it('detecta un cambio de categorías o de número', () => {
    expect(contractorChanges(before, { categorias: ['riego'], trabajadores_asignados: 10 })).toEqual({
      categorias: ['riego'],
      trabajadores_asignados: 10,
    })
  })
})

describe('requirementChip', () => {
  const base: Requirement = {
    clave: 'legal.rtu',
    nombre: 'Constancia RTU',
    texto: '',
    tema: 'legal',
    aplica: 'aplica',
    respuestas_permitidas: ['si', 'no', 'na'],
    exige_archivo: false,
    envio: null,
    respondible: true,
    revisable: false,
    descargable: true,
    reabrible: false,
    retirable: false,
    vencimiento: null,
  }

  it('sin envío, sin respuesta; con envío, su estado', () => {
    expect(requirementChip(base)).toBe('sin_respuesta')
    const envio = { estado: 'rechazado' } as Requirement['envio']
    expect(requirementChip({ ...base, envio })).toBe('rechazado')
  })

  it('lo que no aplica o falta dato manda sobre el envío', () => {
    const envio = { estado: 'aceptado' } as Requirement['envio']
    expect(requirementChip({ ...base, aplica: 'no_aplica', envio })).toBe('no_aplica')
    expect(requirementChip({ ...base, aplica: 'sin_determinar' })).toBe('sin_determinar')
  })

  it('un aceptado vencido se ve como «Vencido» (cuenta como falta); uno reabierto, «reabierta»', () => {
    const envio = { estado: 'aceptado' } as Requirement['envio']
    expect(requirementChip({ ...base, envio, vencimiento: 'vencido' })).toBe('vencido')
    expect(requirementChip({ ...base, envio, vencimiento: 'vence_pronto' })).toBe('aceptado')
    expect(requirementChip({ ...base, envio: { estado: 'reabierta' } as Requirement['envio'] })).toBe('reabierta')
  })
})

describe('nextInboxId', () => {
  it('pasa al que ocupaba su lugar, o al anterior si era el último', () => {
    expect(nextInboxId([1, 2, 3], 2)).toBe(3)
    expect(nextInboxId([1, 2, 3], 3)).toBe(2)
    expect(nextInboxId([1, 2, 3], 1)).toBe(2)
    expect(nextInboxId([1], 1)).toBeNull()
    expect(nextInboxId([1, 2], 9)).toBe(1)
  })
})

describe('filtro del cuestionario', () => {
  const req = (clave: string, over: Partial<Requirement> = {}): Requirement => ({
    clave,
    nombre: clave,
    texto: '',
    tema: 'legal',
    aplica: 'aplica',
    respuestas_permitidas: ['si', 'no', 'na'],
    exige_archivo: false,
    envio: null,
    respondible: true,
    revisable: false,
    descargable: true,
    reabrible: false,
    retirable: false,
    vencimiento: null,
    ...over,
  })
  const envio = (estado: string) => ({ estado }) as Requirement['envio']
  const SECTIONS: QuestionnaireSection[] = [
    {
      numero: 1,
      titulo: 'Legal',
      requisitos: [
        req('sin_respuesta'),
        req('rechazado', { envio: envio('rechazado') }),
        req('por_revisar', { envio: envio('por_revisar') }),
        req('aceptado', { envio: envio('aceptado') }),
      ],
    },
    {
      numero: 3,
      titulo: 'SSO',
      requisitos: [
        req('no_aplica', { aplica: 'no_aplica' }),
        req('sin_determinar', { aplica: 'sin_determinar' }),
        // ya no aplica (cambió la ficha): su envío por revisar no cuenta
        req('no_aplica_por_revisar', { aplica: 'no_aplica', envio: envio('por_revisar') }),
      ],
    },
  ]
  const keys = (view: Parameters<typeof filterQuestionnaire>[1]) =>
    filterQuestionnaire(SECTIONS, view).flatMap((s) => s.requisitos.map((r) => r.clave))

  it('«Lo que falta» = sin respuesta o rechazado, solo de lo que aplica', () => {
    expect(keys('falta')).toEqual(['sin_respuesta', 'rechazado'])
  })

  it('«Por revisar» = envío por revisar de lo que aplica', () => {
    expect(keys('por_revisar')).toEqual(['por_revisar'])
  })

  it('«Todo» deja todo y quita las secciones que quedan vacías', () => {
    expect(keys('todo')).toHaveLength(7)
    expect(filterQuestionnaire(SECTIONS, 'falta').map((s) => s.numero)).toEqual([1])
  })

  it('lo que se acaba de tocar sigue a la vista aunque ya no entre', () => {
    expect(
      filterQuestionnaire(SECTIONS, 'falta', new Set(['por_revisar'])).flatMap((s) => s.requisitos.map((r) => r.clave)),
    ).toEqual(['sin_respuesta', 'rechazado', 'por_revisar'])
  })

  it('cuenta cada vista', () => {
    expect(questionnaireViewCounts(SECTIONS)).toEqual({ falta: 2, por_revisar: 1, todo: 7 })
  })

  it('«Lo que falta» incluye lo reabierto y lo vencido (etapa 2)', () => {
    const extra: QuestionnaireSection[] = [
      {
        numero: 1,
        titulo: 'Legal',
        requisitos: [
          req('reabierta', { envio: envio('reabierta') }),
          req('vencido', { envio: envio('aceptado'), vencimiento: 'vencido' }),
          req('vence_pronto', { envio: envio('aceptado'), vencimiento: 'vence_pronto' }),
        ],
      },
    ]
    expect(filterQuestionnaire(extra, 'falta').flatMap((s) => s.requisitos.map((r) => r.clave))).toEqual([
      'reabierta',
      'vencido',
    ])
  })

  it('quien solo revisa cuenta en «Por revisar» solo lo que puede revisar', () => {
    const mine: QuestionnaireSection[] = [
      {
        numero: 1,
        titulo: 'Legal',
        requisitos: [
          req('mio', { envio: envio('por_revisar'), revisable: true }),
          req('ajeno', { envio: envio('por_revisar'), revisable: false }),
        ],
      },
    ]
    expect(questionnaireViewCounts(mine, true).por_revisar).toBe(1)
    expect(questionnaireViewCounts(mine, false).por_revisar).toBe(2)
    expect(filterQuestionnaire(mine, 'por_revisar', new Set(), true)[0].requisitos.map((r) => r.clave)).toEqual(['mio'])
  })

  it('por defecto: quien gestiona ve lo que falta; quien solo revisa, lo por revisar', () => {
    expect(defaultQuestionnaireView({ manages: true, reviews: true })).toBe('falta')
    expect(defaultQuestionnaireView({ manages: true, reviews: false })).toBe('falta')
    expect(defaultQuestionnaireView({ manages: false, reviews: true })).toBe('por_revisar')
    expect(defaultQuestionnaireView({ manages: false, reviews: false })).toBe('todo')
  })
})

describe('summaryCards', () => {
  it('una tarjeta por categoría con datos, en el orden de la API', () => {
    const cards = summaryCards([
      { categoria: 'riego', completos: 0, con_compromisos: 0, pendientes: 0 },
      { categoria: 'maquinaria', completos: 1, con_compromisos: 2, pendientes: 3 },
      { categoria: 'comedores', completos: 0, con_compromisos: 0, pendientes: 1 },
    ])
    expect(cards.map((c) => c.categoria)).toEqual(['maquinaria', 'comedores'])
    expect(cards[0].total).toBe(6)
  })
})

describe('importNotice', () => {
  it('arma el aviso con la respuesta de confirmar', () => {
    expect(importNotice({ importados: { creados: 50, omitidas: 1 } })).toBe('50 contratistas importados, 1 omitido')
    expect(importNotice({ importados: { creados: 1, omitidas: 0 } })).toBe('1 contratista importado, 0 omitidos')
  })

  it('sin estado válido, nada', () => {
    expect(importNotice(null)).toBeNull()
    expect(importNotice({ importados: { creados: '2' } })).toBeNull()
    expect(importNotice({ aviso: 'otro' })).toBeNull()
  })
})

describe('commitmentsText', () => {
  it('resume abiertos, por vencer y vencidos', () => {
    expect(commitmentsText({ abiertos: 0, por_vencer: 0, vencidos: 0, plan_id: null })).toBe('ninguno abierto')
    expect(commitmentsText({ abiertos: 1, por_vencer: 0, vencidos: 1, plan_id: 3 })).toBe('1 abierto · 1 vencido')
    expect(commitmentsText({ abiertos: 3, por_vencer: 1, vencidos: 2, plan_id: 3 })).toBe(
      '3 abiertos · 1 por vencer · 2 vencidos',
    )
  })
})
