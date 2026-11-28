# apps/web

Frontend de la plataforma: Vite + React 19 + TypeScript, Mantine, TanStack Query y React Router.
Textos en español. Nombre visible: **Agroaceite en Acción** (`src/brand.ts`, logos `public/logo.svg` y
`public/logo-blanco.svg`). Estilo base (marca del cliente): fondo `#F7F7F7`, texto `#1A1D29`, azul principal `#001A71`
(escala `azul` en `src/theme.ts`), texto atenuado en gris 7 (AA), fuente Public Sans (`@fontsource`, sin CDN), sin
degradados. El azul es solo de diseño: los colores con significado (condición, estado, revisión, avance y cumplimiento,
series de los gráficos) no siguen a la marca; el verde de "completada/al día/avance" es la escala `verde`, fija.

    npm install
    npm run dev         # o `make web` desde la raíz: http://localhost:5173 y en la red local (0.0.0.0)
    npm run lint        # oxlint
    npm run typecheck   # tsc -b
    npm run build

En desarrollo Vite reenvía `/api` a `http://127.0.0.1:8000` (`make api`): la cookie de sesión es del mismo
origen, también desde el celular. Prueba en 390 px de ancho.

## Estructura
- `src/api.ts`: `fetch` con la cookie de sesión; errores con el `detail` del backend.
- `src/auth.ts`: `useMe` (null sin sesión), `useLogin`, `useLogout`.
- `src/routes/`: `LoginPage`, `RequireAuth` (redirige a `/login` y vuelve a la página pedida),
  `AppLayout` (barra superior con nombre y "Salir"), `HomePage`.

## Pendiente (siguientes sprints)
Panel · Plan del departamento (tabla + Gantt propio en CSS grid) · Detalle de acción (evidencias, historial) ·
Calendario (FullCalendar núcleo MIT) · Importar Excel · Administración.
