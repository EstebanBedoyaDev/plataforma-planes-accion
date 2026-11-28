import { readFileSync } from 'node:fs'

import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// En desarrollo la API (make api, 127.0.0.1:8000) se sirve por el mismo origen vía proxy:
// la cookie de sesión es del origen de Vite y funciona también desde el celular en la red local.
// En WSL con el repo en un disco de Windows (/mnt/c/...) inotify no avisa de cambios: se usa polling.
const onWindowsDrive = process.cwd().startsWith('/mnt/')
// `vite preview` (web construida) lo usan las pruebas e2e (e2e/): API_PROXY apunta a su API (127.0.0.1:8100).
const apiTarget = process.env.API_PROXY ?? 'http://127.0.0.1:8000'

/** Cabeceras de seguridad de producción (fuente única: infra/caddy/security-headers.caddy, `Nombre "valor"` por
 * línea). `vite preview` las aplica para que la suite e2e corra con la misma CSP que Caddy. Sin HSTS: es HTTP. */
function productionHeaders(): Record<string, string> {
  const file = new URL('../../infra/caddy/security-headers.caddy', import.meta.url)
  const headers: Record<string, string> = {}
  for (const line of readFileSync(file, 'utf8').split('\n')) {
    const m = /^\s*([A-Za-z-]+)\s+"(.*)"\s*$/.exec(line)
    if (m && m[1] !== 'Strict-Transport-Security') headers[m[1]] = m[2]
  }
  if (!headers['Content-Security-Policy']) throw new Error('Falta la CSP en infra/caddy/security-headers.caddy')
  return headers
}

export default defineConfig({
  plugins: [react()],
  server: {
    host: '0.0.0.0',
    port: 5173,
    strictPort: true,
    watch: onWindowsDrive ? { usePolling: true, interval: 300 } : undefined,
    proxy: {
      '/api': apiTarget,
    },
  },
  preview: {
    headers: productionHeaders(),
    host: '127.0.0.1',
    port: 4173,
    strictPort: true,
    proxy: {
      '/api': apiTarget,
    },
  },
})
