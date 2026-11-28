import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// En desarrollo la API (make api, 127.0.0.1:8000) se sirve por el mismo origen vía proxy:
// la cookie de sesión es del origen de Vite y funciona también desde el celular en la red local.
// En WSL con el repo en un disco de Windows (/mnt/c/...) inotify no avisa de cambios: se usa polling.
const onWindowsDrive = process.cwd().startsWith('/mnt/')
// `vite preview` (web construida) lo usan las pruebas e2e (e2e/): API_PROXY apunta a su API (127.0.0.1:8100).
const apiTarget = process.env.API_PROXY ?? 'http://127.0.0.1:8000'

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
    host: '127.0.0.1',
    port: 4173,
    strictPort: true,
    proxy: {
      '/api': apiTarget,
    },
  },
})
