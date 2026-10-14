import { Navigate, Route, Routes } from 'react-router'

import { AppLayout } from './routes/AppLayout'
import { HomePage } from './routes/HomePage'
import { LoginPage } from './routes/LoginPage'
import { RequireAuth } from './routes/RequireAuth'

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route element={<RequireAuth />}>
        <Route element={<AppLayout />}>
          <Route index element={<HomePage />} />
        </Route>
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
