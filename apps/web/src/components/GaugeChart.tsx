// Velocímetro de un departamento en «Avance por departamento» (Indicadores – Áreas; fase 11, reglas-negocio §4.1).
// SVG propio: semicírculo con bandas de color con significado (rojo, amarillo, verde: `GAUGE_BANDS`, nunca la marca)
// y aguja en el % de completadas. La geometría vive en `src/gauge.ts`.
import { Box, SimpleGrid, Stack, Text, UnstyledButton } from '@mantine/core'
import { useEffect, useState } from 'react'

import type { GaugeRow } from '../dashboard'
import { arcPath, bandOf, GAUGE_COLOR, gaugeArcs, needleAngle } from '../gauge'
import { formatPct } from '../labels'
import classes from './GaugeChart.module.css'

const CX = 100
const CY = 100
const R = 78
const STROKE = 18

function Gauge({ ratio }: { ratio: number | null }) {
  // La aguja parte de 0 % y llega a su valor al montar (transición corta; sin ella con reduced-motion)
  const [shown, setShown] = useState(0)
  useEffect(() => {
    if (ratio === null) return
    const id = window.requestAnimationFrame(() => setShown(ratio))
    return () => window.cancelAnimationFrame(id)
  }, [ratio])
  return (
    <svg viewBox="0 0 200 112" className={classes.svg} aria-hidden>
      {gaugeArcs().map((a) => (
        <path
          key={a.color}
          d={arcPath(CX, CY, R, a.from, a.to)}
          fill="none"
          stroke={GAUGE_COLOR[a.color]}
          strokeWidth={STROKE}
          opacity={ratio === null ? 0.35 : 1}
        />
      ))}
      {ratio !== null && (
        <g className={classes.needle} style={{ transform: `rotate(${needleAngle(shown)}deg)` }}>
          <polygon points={`${CX - 4},${CY} ${CX},${CY - R + 6} ${CX + 4},${CY}`} fill="var(--mantine-color-dark-7)" />
        </g>
      )}
      <circle cx={CX} cy={CY} r={8} fill="var(--mantine-color-dark-7)" />
    </svg>
  )
}

/** Un velocímetro por departamento (2 por fila en el celular); clic = filtro «Área» con ese departamento. */
export function DepartmentGauges({ rows, onPick }: { rows: GaugeRow[]; onPick: (valor: string) => void }) {
  return (
    <SimpleGrid cols={{ base: 2, sm: 3, md: 4, xl: 6 }} spacing="sm" role="list" aria-label="Avance por departamento">
      {rows.map((r) => {
        const band = bandOf(r.avance)
        const pct = r.avance === null ? '—' : formatPct(r.avance)
        return (
          <div key={r.valor} role="listitem">
            <UnstyledButton
              className={classes.item}
              w="100%"
              onClick={() => onPick(r.valor)}
              aria-label={`${r.nombre}: ${r.avance === null ? 'sin acciones' : `${pct} de avance`}, ${r.completadas} de ${r.total} completadas`}
              data-banda={band ?? 'sin-acciones'}
            >
              <Stack gap={4} align="center">
                <Gauge ratio={r.avance} />
                <Text size="sm" fw={600} ta="center" lh={1.25} style={{ overflowWrap: 'anywhere' }}>
                  {r.nombre}
                </Text>
                <Box className={classes.pct}>{pct}</Box>
                <Text size="xs" c="dimmed">
                  {r.completadas} de {r.total}
                </Text>
              </Stack>
            </UnstyledButton>
          </div>
        )
      })}
    </SimpleGrid>
  )
}
