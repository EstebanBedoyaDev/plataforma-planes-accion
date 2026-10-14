import { createTheme, type MantineColorsTuple } from '@mantine/core'

export const COLORS = {
  background: '#F4F5F2',
  text: '#16201B',
  primary: '#1E5B45',
} as const

// Escala del verde principal; el tono 7 es #1E5B45 (botones, enlaces, barra superior).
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
  primaryColor: 'verde',
  primaryShade: 7,
  colors: { verde },
  black: COLORS.text,
  fontFamily: '"Public Sans", system-ui, -apple-system, "Segoe UI", Roboto, sans-serif',
  headings: { fontFamily: '"Public Sans", system-ui, sans-serif', fontWeight: '700' },
  defaultRadius: 'md',
  defaultGradient: { from: 'verde', to: 'verde', deg: 0 }, // sin degradados
})
