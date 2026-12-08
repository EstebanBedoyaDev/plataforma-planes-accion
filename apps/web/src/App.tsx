import { Loader } from '@mantine/core'
import { lazy, type ReactNode, Suspense } from 'react'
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
// Contratistas (fase 10): módulo aparte, fuera del paquete principal
const ContractorsPage = lazy(() => import('./routes/ContractorsPage'))
const ContractorDetailPage = lazy(() => import('./routes/ContractorDetailPage'))
const ContractorReviewersPage = lazy(() => import('./routes/ContractorReviewersPage'))
const ContractorImportPage = lazy(() => import('./routes/ContractorImportPage'))
const ContractorReviewPage = lazy(() => import('./routes/ContractorReviewPage'))

const lazyPage = (page: ReactNode) => <Suspense fallback={<Loader aria-label="Cargando" />}>{page}</Suspense>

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
          <Route path="contratistas" element={lazyPage(<ContractorsPage />)} />
          <Route path="contratistas/revisores" element={lazyPage(<ContractorReviewersPage />)} />
          <Route path="contratistas/importar" element={lazyPage(<ContractorImportPage />)} />
          <Route path="contratistas/revisar" element={lazyPage(<ContractorReviewPage />)} />
          <Route path="contratistas/:id" element={lazyPage(<ContractorDetailPage />)} />
          <Route path="mi-cuenta" element={<MyAccountPage />} />
        </Route>
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
