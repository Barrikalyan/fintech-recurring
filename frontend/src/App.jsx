import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { Toaster } from 'react-hot-toast'
import ProtectedRoute from './components/ProtectedRoute'
import { AuthProvider } from './context/AuthContext'
import DashboardLayout from './layouts/DashboardLayout'
import Alerts from './pages/Alerts'
import AnomalyDetection from './pages/AnomalyDetection'
import CostOptimization from './pages/CostOptimization'
import Dashboard from './pages/Dashboard'
import Investigator from './pages/Investigator'
import Login from './pages/Login'
import Notifications from './pages/Notifications'
import Register from './pages/Register'
import Settings from './pages/Settings'
import Subscriptions from './pages/Subscriptions'
import Transactions from './pages/Transactions'
import UpcomingPayments from './pages/UpcomingPayments'
import UploadStatement from './pages/UploadStatement'

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Toaster
          position="top-right"
          toastOptions={{
            duration: 3500,
            style: {
              borderRadius: '12px',
              background: '#0B1528',
              color: '#f8fafc',
              fontSize: '13px',
            },
          }}
        />
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/register" element={<Register />} />

          <Route
            path="/"
            element={
              <ProtectedRoute>
                <DashboardLayout />
              </ProtectedRoute>
            }
          >
            <Route index element={<Dashboard />} />
            <Route path="transactions" element={<Transactions />} />
            <Route path="upload" element={<UploadStatement />} />
            <Route path="subscriptions" element={<Subscriptions />} />
            <Route path="upcoming" element={<UpcomingPayments />} />
            <Route path="anomalies" element={<AnomalyDetection />} />
            <Route path="optimization" element={<CostOptimization />} />
            <Route path="investigator" element={<Investigator />} />
            <Route path="notifications" element={<Notifications />} />
            <Route path="alerts" element={<Alerts />} />
            <Route path="settings" element={<Settings />} />
          </Route>

          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  )
}
