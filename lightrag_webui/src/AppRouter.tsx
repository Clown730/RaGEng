import '@/lib/extensions'; // Import all global extensions
import { HashRouter as Router, Routes, Route, useNavigate } from 'react-router-dom'
import { useEffect, useState } from 'react'
import { useAuthStore } from '@/stores/state'
import { navigationService } from '@/services/navigation'
import { getAccessToken } from '@/lib/authTokens'
import { isElectronRuntime } from '@/lib/runtimeConfig'
import { backendBaseUrl } from '@/lib/constants'
import { Toaster } from 'sonner'
import { LoaderCircle } from 'lucide-react'
import App from './App'
import LoginPage from '@/features/LoginPage'
import ElectronBackendSetup from '@/features/ElectronBackendSetup'
import ThemeProvider from '@/components/ThemeProvider'

const StartupScreen = () => (
  <div className="flex h-screen w-screen items-center justify-center bg-slate-50 text-slate-950 dark:bg-slate-950 dark:text-slate-50">
    <div className="flex w-full max-w-sm flex-col items-center gap-3 rounded-lg border bg-background px-6 py-5 text-center shadow-sm">
      <LoaderCircle className="size-5 animate-spin text-emerald-500" aria-hidden="true" />
      <div className="space-y-1">
        <p className="text-sm font-semibold">Opening LightRAG</p>
        <p className="text-xs text-muted-foreground">
          Checking the desktop session and backend connection.
        </p>
      </div>
    </div>
  </div>
)

const AppContent = () => {
  const [initializing, setInitializing] = useState(true)
  const { isAuthenticated } = useAuthStore()
  const navigate = useNavigate()

  // Set navigate function for navigation service
  useEffect(() => {
    navigationService.setNavigate(navigate)
  }, [navigate])

  // Token validity check
  useEffect(() => {

    const checkAuth = async () => {
      try {
        const token = getAccessToken()

        if (token && isAuthenticated) {
          setInitializing(false);
          return;
        }

        if (!token) {
          useAuthStore.getState().logout()
        }
      } catch (error) {
        console.error('Auth initialization error:', error)
        if (!isAuthenticated) {
          useAuthStore.getState().logout()
        }
      } finally {
        setInitializing(false)
      }
    }

    checkAuth()

    return () => {
    }
  }, [isAuthenticated])

  // Redirect effect for protected routes
  useEffect(() => {
    if (!initializing && !isAuthenticated) {
      const currentPath = window.location.hash.slice(1);
      if (currentPath !== '/login') {
        console.log('Not authenticated, redirecting to login');
        navigate('/login');
      }
    }
  }, [initializing, isAuthenticated, navigate]);

  if (isElectronRuntime() && !backendBaseUrl) {
    return <ElectronBackendSetup />
  }

  // Show nothing while initializing
  if (initializing) {
    return <StartupScreen />
  }

  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        path="/*"
        element={isAuthenticated ? <App /> : null}
      />
    </Routes>
  )
}

const AppRouter = () => {
  return (
    <ThemeProvider>
      <Router>
        <AppContent />
        <Toaster
          position="bottom-center"
          theme="system"
          closeButton
          richColors
        />
      </Router>
    </ThemeProvider>
  )
}

export default AppRouter
