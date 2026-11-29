import { createTheme, type CSSVariablesResolver, type MantineColorsTuple } from '@mantine/core'

/** Marca del cliente "Agroaceite en Acción": azul #001A71 y blanco (solo diseño). */
export const COLORS = {
  background: '#F7F7F7',
  text: '#1A1D29',
  primary: '#001A71',
} as const

// Escala del azul de marca; el tono 7 es #001A71 (barra superior, botones, enlaces). Contraste AA medido: blanco
// sobre los tonos 6 a 9 ≥ 9,9:1; el tono 7 sobre el fondo, blanco o los tonos 0 y 1 ≥ 10,5:1.
const azul: MantineColorsTuple = [
  '#e8ecf8',
  '#cfd7ef',
  '#9fb0df',
  '#6c85cd',
  '#4262be',
  '#274bb3',
  '#153a9a',
  '#001a71',
  '#00135a',
  '#000c40',
]

// Verde con SIGNIFICADO (no es de marca): completada, activo, al día, aprobada, avance y cumplimiento (labels.ts,
// tablero). No cambia con la marca; solo deja de ser el color principal.
const verde: MantineColorsTuple = [
  '#eaf4ef',
  '#d6e8de',
  '#a9d0bb',
  '#79b796',
  '#52a177',
  '#3a8a63',
  '#2a7253',
  '#1e5b45',
  '#164635',
  '#0d3125',
]

export const theme = createTheme({
  primaryColor: 'azul',
  primaryShade: 7,
  colors: { azul, verde },
  black: COLORS.text,
  // Inter para el texto y Public Sans para los títulos (autoalojadas en main.tsx)
  fontFamily: 'Inter, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif',
  headings: { fontFamily: '"Public Sans", system-ui, sans-serif', fontWeight: '700' },
  defaultRadius: 'md',
  defaultGradient: { from: 'azul', to: 'azul', deg: 0 }, // sin degradados
})

/** Texto atenuado en gris 7 (7,6:1 sobre el fondo): el gris 6 de Mantine (3,1:1) no llega a WCAG AA. */
export const cssVariablesResolver: CSSVariablesResolver = () => ({
  variables: {},
  light: { '--mantine-color-dimmed': 'var(--mantine-color-gray-7)' },
  dark: {},
})
