import { Text } from '@mantine/core'
import { useEffect, useState } from 'react'

import { pad2, splitRemaining } from '../countdown'
import classes from './CountdownFlip.module.css'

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
 * Cuenta regresiva «flip» (fase 11): casillas Días · Horas · Minutos · Segundos hasta `fin` (instante UTC de la API:
 * 23:59:59 de la fecha en la planta), en el azul de la marca; rojo si es urgente. La casilla que cambia voltea (sin
 * animación con reduced-motion). Decorativa para el lector de pantalla (`aria-hidden`, sin aria-live): el texto
 * accesible («Faltan N días») lo pone la tarjeta. Al llegar a `fin`, «Plan finalizado».
 */
export function CountdownFlip({ fin, urgente, size = 'md' }: { fin: string; urgente: boolean; size?: 'md' | 'sm' }) {
  const now = useNow(Date.parse(fin))
  const r = splitRemaining(fin, now)
  if (r.terminado) {
    return (
      <Text fw={700} c={urgente ? 'red.8' : 'azul.7'} aria-hidden>
        Plan finalizado
      </Text>
    )
  }
  const cls = [
    classes.row,
    size === 'sm' ? classes.sm : '',
    urgente ? classes.urgent : '',
    r.dias >= 100 ? classes.long : '',
  ].join(' ')
  return (
    <div className={cls} aria-hidden data-countdown data-urgente={urgente || undefined}>
      {UNITS.map(([key, label]) => (
        <div key={key} className={classes.unit}>
          <div className={classes.tile}>
            {/* la clave reinicia el volteo del número que cambia */}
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
