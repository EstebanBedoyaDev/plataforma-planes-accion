# apps/web

Frontend de la plataforma: Vite + React 19 + TypeScript, Mantine, TanStack Query y React Router.
Textos en español. Estilo base: fondo `#F4F5F2`, texto `#16201B`, verde principal `#1E5B45`
(`src/theme.ts`), fuente Public Sans (`@fontsource`, sin CDN), sin degradados.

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
