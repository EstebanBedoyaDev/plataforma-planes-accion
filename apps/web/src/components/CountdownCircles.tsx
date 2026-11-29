import { Text } from '@mantine/core'
import { useEffect, useState } from 'react'

import { pad2, splitRemaining } from '../countdown'
import classes from './CountdownCircles.module.css'

/** Hora actual que avanza cada segundo hasta `stopAt` (ms). Vive solo aquí: el resto de la página no se vuelve a
 * dibujar con cada tic. */
function useNow(stopAt: number): number {
  const [now, setNow] = useState(() => Date.now())
  const done = now >= stopAt
  useEffect(() => {
    if (done) return
    const id = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(id)
  }, [done])
  return now
}

const UNITS = [
  ['dias', 'Días'],
  ['horas', 'Horas'],
  ['minutos', 'Minutos'],
  ['segundos', 'Segundos'],
] as const

/**
 * Días · Horas · Minutos · Segundos hasta `fin` (instante UTC de la API: 23:59:59 de la fecha en la planta). Los
 * círculos son decorativos para el lector de pantalla (`aria-hidden`, sin aria-live): el texto accesible («Faltan N
 * días») lo pone la tarjeta. Al llegar a `fin`, «Plan finalizado».
 */
export function CountdownCircles({
  fin,
  urgente,
  size = 'md',
}: {
  fin: string
  urgente: boolean
  size?: 'md' | 'sm'
}) {
  const now = useNow(Date.parse(fin))
  const r = splitRemaining(fin, now)
  if (r.terminado) {
    return (
      <Text fw={700} c={urgente ? 'red.8' : 'azul.7'} aria-hidden>
        Plan finalizado
      </Text>
    )
  }
  const cls = [classes.row, size === 'sm' ? classes.sm : '', urgente ? classes.urgent : ''].join(' ')
  return (
    <div className={cls} aria-hidden data-countdown>
      {UNITS.map(([key, label]) => (
        <div key={key} className={classes.unit}>
          <div className={classes.circle}>
            {/* la clave reinicia la transición del número que cambia (sin animación con reduced-motion) */}
            <span key={r[key]} className={classes.value}>
              {key === 'dias' ? r[key] : pad2(r[key])}
            </span>
          </div>
          <span className={classes.label}>{label}</span>
        </div>
      ))}
    </div>
  )
}
