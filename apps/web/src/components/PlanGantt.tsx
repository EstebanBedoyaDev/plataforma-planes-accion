import { Group, Text } from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { type CSSProperties, type KeyboardEvent, useEffect, useRef } from 'react'

import { conditionCssColor } from '../calendarEvents'
import { toIso } from '../dates'
import { barOf, buildScale, type GanttBar, type GanttScale, rowLabel } from '../gantt'
import { CONDITION_LABEL, CONDITION_URGENCY, formatDate } from '../labels'
import type { Action } from '../plans'
import { ConditionBadge } from './ConditionBadge'
import classes from './PlanGantt.module.css'

/** Píxeles por día y ancho de la columna fija: escritorio y celular (390 px). */
const LAYOUT = { desktop: { px: 6, fixed: 320 }, mobile: { px: 4, fixed: 140 } }

const LEGEND_CONDITIONS = Object.keys(CONDITION_URGENCY).sort((a, b) => CONDITION_URGENCY[a] - CONDITION_URGENCY[b])

/**
 * Cronograma (Gantt) del plan, de solo lectura: nada se arrastra; la fecha límite la cambia el aprobador desde el
 * formulario, con motivo. Precisión de día (src/gantt.ts); "Hoy" es el de la planta (`hoyPlanta`, de la API).
 * Cada fila es un botón (Tab, Enter, flechas ↑/↓) que abre el mismo detalle que la lista.
 */
export function PlanGantt({
  actions,
  hoyPlanta,
  onOpen,
}: {
  actions: Action[]
  hoyPlanta: string
  onOpen: (a: Action) => void
}) {
  const mobile = useMediaQuery('(max-width: 36em)')
  const { px, fixed } = mobile ? LAYOUT.mobile : LAYOUT.desktop
  const rows = [...actions].sort((a, b) => a.seq - b.seq)
  const scale = buildScale(rows, hoyPlanta)
  const scrollerRef = useRef<HTMLDivElement>(null)
  const todayOffset = scale?.todayOffset ?? null

  // Al abrir (y al cambiar de escala), "Hoy" a la vista: centrado en la zona de la escala si se puede; el
  // navegador recorta el desplazamiento a los extremos.
  useEffect(() => {
    const el = scrollerRef.current
    if (!el || todayOffset === null) return
    el.scrollLeft = Math.max(0, (todayOffset + 0.5) * px - (el.clientWidth - fixed) / 2)
  }, [todayOffset, px, fixed])

  if (!scale) return null

  const vars = {
    '--px': `${px}px`,
    '--fixed': `${fixed}px`,
    '--timeline': `${scale.days * px}px`,
  } as CSSProperties

  // ↑/↓ mueven el foco entre filas (Tab también funciona)
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return
    const buttons = Array.from(e.currentTarget.querySelectorAll<HTMLButtonElement>('button[data-gantt-row]'))
    const i = buttons.indexOf(document.activeElement as HTMLButtonElement)
    if (i < 0) return
    e.preventDefault()
    buttons[Math.min(Math.max(i + (e.key === 'ArrowDown' ? 1 : -1), 0), buttons.length - 1)].focus()
  }

  return (
    <div>
      {scale.todayOffset === null && (
        <Text size="sm" c="dimmed" mb="xs">
          Hoy ({formatDate(hoyPlanta)}) está fuera del cronograma.
        </Text>
      )}
      <div ref={scrollerRef} className={classes.scroller} style={vars}>
        <div className={classes.inner} onKeyDown={onKeyDown}>
          <Header scale={scale} px={px} short={mobile} />
          {rows.map((a) => (
            <button
              key={a.id}
              type="button"
              data-gantt-row
              className={classes.row}
              aria-label={rowLabel(a)}
              onClick={() => onOpen(a)}
            >
              <span className={classes.fixed}>
                <Text span size="xs" c="dimmed">
                  N.º {a.seq}
                  {!mobile && ` · ${a.responsable?.nombre ?? 'Sin asignar'}`}
                </Text>
                <Text span size="sm" lineClamp={mobile ? 2 : 1}>
                  {a.accion}
                </Text>
                <span>
                  <ConditionBadge condicion={a.condicion} dias={a.dias_restantes} />
                </span>
              </span>
              <span className={classes.timeline} aria-hidden>
                <Bar bar={barOf(a, scale)} condicion={a.condicion} px={px} />
                {scale.todayOffset !== null && (
                  <span className={classes.today} style={{ left: (scale.todayOffset + 0.5) * px }} />
                )}
              </span>
            </button>
          ))}
        </div>
      </div>
      <Legend />
    </div>
  )
}

function Header({ scale, px, short }: { scale: GanttScale; px: number; short: boolean }) {
  return (
    <div aria-hidden>
      <div className={`${classes.header} ${classes.headerRow}`}>
        <span className={classes.fixed} />
        <span className={classes.timeline} style={{ backgroundImage: 'none' }}>
          {scale.months.map((m) => (
            <span
              key={m.offset}
              className={`${classes.headerCell} ${classes.month}`}
              style={{ left: m.offset * px, width: m.length * px }}
              title={m.label}
            >
              <span className={classes.monthText}>{short ? m.shortLabel : m.label}</span>
            </span>
          ))}
        </span>
      </div>
      <div className={`${classes.header} ${classes.headerRow}`}>
        <span className={classes.fixed}>Acción</span>
        <span className={classes.timeline} style={{ backgroundImage: 'none' }}>
          {scale.weeks.map((w) => (
            <span
              key={w.offset}
              className={classes.headerCell}
              style={{ left: w.offset * px, width: 7 * px }}
              title={`Semana del ${formatDate(toIso(scale.startDay + w.offset))}`}
            >
              {w.label}
            </span>
          ))}
          {scale.todayOffset !== null && (
            <span className={classes.todayLabel} style={{ left: (scale.todayOffset + 0.5) * px }}>
              Hoy
            </span>
          )}
        </span>
      </div>
    </div>
  )
}

function Bar({ bar, condicion, px }: { bar: GanttBar; condicion: string; px: number }) {
  const colors = {
    '--bar-bg': conditionCssColor(condicion, 2),
    '--bar-border': conditionCssColor(condicion, 7),
  } as CSSProperties
  const cancelled = bar.cancelled ? ` ${classes.cancelled}` : ''
  return (
    <>
      {bar.kind === 'milestone' ? (
        <span
          className={classes.milestone + cancelled}
          style={{ ...colors, left: (bar.offset + 0.5) * px }}
        />
      ) : (
        <span
          className={classes.bar + cancelled}
          style={{ ...colors, left: bar.offset * px, width: bar.length * px }}
        >
          {bar.progressLength !== null && (
            <span className={classes.progress} style={{ width: bar.progressLength * px }} />
          )}
        </span>
      )}
      {bar.originalDueOffset !== null && (
        <span className={classes.originalDue} style={{ left: (bar.originalDueOffset + 1) * px }} />
      )}
      {bar.closeOffset !== null && (
        <span className={classes.close} style={{ left: (bar.closeOffset + 0.5) * px }} />
      )}
    </>
  )
}

function Legend() {
  return (
    <Group gap="md" mt="xs" component="ul" style={{ listStyle: 'none', padding: 0 }} aria-label="Leyenda">
      {LEGEND_CONDITIONS.map((c) => (
        <Group key={c} gap={6} component="li" wrap="nowrap">
          <span
            className={classes.swatch}
            style={{ background: conditionCssColor(c, 2), border: `1px solid ${conditionCssColor(c, 7)}` }}
          />
          <Text span size="xs">
            {CONDITION_LABEL[c]}
          </Text>
        </Group>
      ))}
      <Group gap={6} component="li" wrap="nowrap">
        <span className={classes.legendDiamond} />
        <Text span size="xs">
          Sin fecha de inicio (solo fecha límite)
        </Text>
      </Group>
      <Group gap={6} component="li" wrap="nowrap">
        <span className={classes.legendDash} />
        <Text span size="xs">
          Fecha límite original (reprogramada)
        </Text>
      </Group>
      <Group gap={6} component="li" wrap="nowrap">
        <span className={classes.legendDot} />
        <Text span size="xs">
          Fecha de cierre
        </Text>
      </Group>
      <Group gap={6} component="li" wrap="nowrap">
        <span className={classes.legendToday} />
        <Text span size="xs">
          Hoy en la planta
        </Text>
      </Group>
      <Text size="xs" c="dimmed" component="li">
        Relleno oscuro = avance registrado · atenuada = cancelada
      </Text>
    </Group>
  )
}
