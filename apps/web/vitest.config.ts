import { defineConfig } from 'vitest/config'

// Solo módulos puros (fechas del Gantt y del calendario): entorno node, sin DOM.
export default defineConfig({
  test: {
    environment: 'node',
    include: ['src/**/*.test.ts'],
  },
})
