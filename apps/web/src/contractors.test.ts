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
