import { Loader } from '@mantine/core'
import { lazy, Suspense } from 'react'
import { Navigate, Route, Routes } from 'react-router'

import { AppLayout } from './routes/AppLayout'
import { DepartmentsPage } from './routes/DepartmentsPage'
import { HomePage } from './routes/HomePage'
import { ImportPage } from './routes/ImportPage'
import { IndicatorsPage, IndicatorsRedirect } from './routes/IndicatorsPage'
import { InvitationPage } from './routes/InvitationPage'
import { LoginPage } from './routes/LoginPage'
import { MyAccountPage } from './routes/MyAccountPage'
import { PlanDetailPage } from './routes/PlanDetailPage'
import { PlansPage } from './routes/PlansPage'
import { RequireAuth } from './routes/RequireAuth'
import { UsersPage } from './routes/UsersPage'

// Carga diferida: FullCalendar no entra en el paquete principal
const CalendarPage = lazy(() => import('./routes/CalendarPage'))

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/invitacion" element={<InvitationPage />} />
      <Route element={<RequireAuth />}>
        <Route element={<AppLayout />}>
          <Route index element={<HomePage />} />
          <Route path="departamentos" element={<DepartmentsPage />} />
          <Route path="usuarios" element={<UsersPage />} />
          <Route path="planes" element={<PlansPage />} />
          <Route path="planes/:id" element={<PlanDetailPage />} />
          <Route path="indicadores" element={<IndicatorsRedirect />} />
          <Route path="indicadores/areas" element={<IndicatorsPage key="areas" tipo="areas" />} />
          <Route
            path="indicadores/infraestructura"
            element={<IndicatorsPage key="infraestructura" tipo="infraestructura" />}
          />
          <Route
            path="calendario"
            element={
              <Suspense fallback={<Loader aria-label="Cargando" />}>
                <CalendarPage />
              </Suspense>
            }
          />
          <Route path="importar" element={<ImportPage />} />
          <Route path="mi-cuenta" element={<MyAccountPage />} />
        </Route>
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
