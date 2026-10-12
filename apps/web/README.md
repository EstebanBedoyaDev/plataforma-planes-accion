# apps/web (sprint 0)

Se crea en el sprint 0 con Claude Code:

    npm create vite@latest . -- --template react-ts
    npm i @tanstack/react-query react-router-dom @mantine/core @mantine/hooks @mantine/dates @mantine/dropzone \
          @fullcalendar/react @fullcalendar/daygrid @fullcalendar/interaction openapi-fetch
    npm i -D openapi-typescript vitest @testing-library/react

Pantallas (ver prototipo): Panel · Plan del departamento (tabla + Gantt) · Detalle de acción (evidencias,
historial) · Calendario · Importar Excel · Administración.
El prototipo navegable con los datos reales de RH y SSO es la referencia visual.
