import { useState } from 'react'
import { Outlet, useLocation, useNavigate } from 'react-router-dom'
import toast from 'react-hot-toast'
import ConfirmDialog from '../components/ConfirmDialog'
import Navbar from '../components/Navbar'
import Sidebar from '../components/Sidebar'
import { useAuth } from '../context/AuthContext'

const ROUTE_TITLES = {
  '/': 'Financial Overview',
  '/transactions': 'Transactions',
  '/upload': 'Upload Bank Statement',
  '/subscriptions': 'Recurring Subscriptions',
  '/upcoming': 'Upcoming Subscriptions',
  '/anomalies': 'Anomaly Detection (Module 3)',
  '/optimization': 'Cost Optimization Agent',
  '/investigator': 'AI Investigator (Multi-Agent)',
  '/notifications': 'Notification Center',
  '/alerts': 'Payment Alerts & Predictions',
  '/settings': 'Account Settings',
}

export default function DashboardLayout() {
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [logoutDialogOpen, setLogoutDialogOpen] = useState(false)
  const [isLoggingOut, setIsLoggingOut] = useState(false)
  const { logout } = useAuth()
  const location = useLocation()
  const navigate = useNavigate()

  const pageTitle = ROUTE_TITLES[location.pathname] || 'Smart Fintech Agent'

  const handleConfirmLogout = async () => {
    setIsLoggingOut(true)
    try {
      await logout()
      toast.success('Signed out successfully.')
      navigate('/login', { replace: true })
    } finally {
      setIsLoggingOut(false)
      setLogoutDialogOpen(false)
    }
  }

  return (
    <div className="flex min-h-screen bg-slate-50 text-slate-900">
      <Sidebar
        isOpen={sidebarOpen}
        onClose={() => setSidebarOpen(false)}
        onRequestLogout={() => setLogoutDialogOpen(true)}
      />

      <div className="flex min-w-0 flex-1 flex-col">
        <Navbar title={pageTitle} onMenuClick={() => setSidebarOpen(true)} />
        <main className="mx-auto w-full max-w-7xl flex-1 p-4 sm:p-6 lg:p-8">
          <Outlet />
        </main>
      </div>

      <ConfirmDialog
        open={logoutDialogOpen}
        title="Sign out of Smart Fintech Agent?"
        description="Your active session token will be cleared from this device. You can sign back in anytime."
        confirmLabel="Sign out"
        onConfirm={handleConfirmLogout}
        onCancel={() => setLogoutDialogOpen(false)}
        isBusy={isLoggingOut}
      />
    </div>
  )
}
