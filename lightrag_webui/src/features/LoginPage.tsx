import { useState, useEffect, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuthStore } from '@/stores/state'
import { useSettingsStore } from '@/stores/settings'
import { loginToServer, getAuthStatus, refreshServerSession } from '@/api/lightrag'
import { clearAccessToken, getRefreshToken, setRefreshToken } from '@/lib/authTokens'
import { isElectronRuntime } from '@/lib/runtimeConfig'
import { toast } from 'sonner'
import { useTranslation } from 'react-i18next'
import { Card, CardContent, CardHeader } from '@/components/ui/Card'
import Input from '@/components/ui/Input'
import Button from '@/components/ui/Button'
import { LoaderCircle, ZapIcon } from 'lucide-react'
import AppSettings from '@/components/AppSettings'
import { backendBaseUrl } from '@/lib/constants'

const LoginStartupScreen = () => (
  <div className="flex h-screen w-screen items-center justify-center bg-slate-50 text-slate-950 dark:bg-slate-950 dark:text-slate-50">
    <Card className="mx-4 w-full max-w-sm rounded-lg">
      <CardContent className="flex flex-col items-center gap-3 px-6 py-6 text-center">
        <LoaderCircle className="size-5 animate-spin text-emerald-500" aria-hidden="true" />
        <div className="space-y-1">
          <p className="text-sm font-semibold">Connecting to LightRAG</p>
          <p className="text-xs text-muted-foreground">
            {backendBaseUrl || 'No backend URL is configured.'}
          </p>
        </div>
      </CardContent>
    </Card>
  </div>
)

const LoginPage = () => {
  const navigate = useNavigate()
  const { login, isAuthenticated } = useAuthStore()
  const { t } = useTranslation()
  const [loading, setLoading] = useState(false)
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [checkingAuth, setCheckingAuth] = useState(true)
  const authCheckRef = useRef(false); // Prevent duplicate calls in Vite dev mode

  useEffect(() => {
    console.log('LoginPage mounted')
  }, []);

  // Check if authentication is configured, skip login if not
  useEffect(() => {

    const checkAuthConfig = async () => {
      // Prevent duplicate calls in Vite dev mode
      if (authCheckRef.current) {
        return;
      }
      authCheckRef.current = true;

      try {
        // If already authenticated, redirect to home
        if (isAuthenticated) {
          navigate('/')
          return
        }

        if (isElectronRuntime()) {
          const refreshToken = await getRefreshToken()
          if (refreshToken) {
            try {
              const response = await refreshServerSession(refreshToken, 'electron')
              if (response.refresh_token) {
                await setRefreshToken(response.refresh_token)
              }
              const isGuestMode = response.auth_mode === 'disabled'
              login(response.access_token, isGuestMode, response.core_version, response.api_version, response.webui_title || null, response.webui_description || null)
              navigate('/')
              return
            } catch (error) {
              console.warn('Stored Electron session could not be refreshed:', error)
              clearAccessToken()
            }
          }
        }

        // Check auth status
        const status = await getAuthStatus()

        // Set session flag for version check to avoid duplicate checks in App component
        if (status.core_version || status.api_version) {
          sessionStorage.setItem('VERSION_CHECKED_FROM_LOGIN', 'true');
        }

        if (!status.auth_configured && status.access_token) {
          // If auth is not configured, use the guest token and redirect
          login(status.access_token, true, status.core_version, status.api_version, status.webui_title || null, status.webui_description || null)
          if (status.message) {
            toast.info(status.message)
          }
          navigate('/')
          return
        }

        // Only set checkingAuth to false if we need to show the login page
        setCheckingAuth(false);

      } catch (error) {
        console.error('Failed to check auth configuration:', error)
        // Also set checkingAuth to false in case of error
        setCheckingAuth(false);
      }
      // Removed finally block as we're setting checkingAuth earlier
    }

    // Execute immediately
    checkAuthConfig()

    // Cleanup function to prevent state updates after unmount
    return () => {
    }
  }, [isAuthenticated, login, navigate])

  // Don't render anything while checking auth
  if (checkingAuth) {
    return <LoginStartupScreen />
  }

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    if (!username || !password) {
      toast.error(t('login.errorEmptyFields'))
      return
    }

    try {
      setLoading(true)
      const response = await loginToServer(username, password)

      // Get previous username from localStorage
      const previousUsername = localStorage.getItem('LIGHTRAG-PREVIOUS-USER')

      // Check if it's the same user logging in again
      const isSameUser = previousUsername === username

      // If it's not the same user, clear chat history
      if (isSameUser) {
        console.log('Same user logging in, preserving chat history')
      } else {
        console.log('Different user logging in, clearing chat history')
        // Directly clear chat history instead of setting a flag
        useSettingsStore.getState().setRetrievalHistory([])
      }

      // Update previous username
      localStorage.setItem('LIGHTRAG-PREVIOUS-USER', username)

      // Check authentication mode
      const isGuestMode = response.auth_mode === 'disabled'
      if (response.refresh_token) {
        await setRefreshToken(response.refresh_token)
      }
      login(response.access_token, isGuestMode, response.core_version, response.api_version, response.webui_title || null, response.webui_description || null)

      // Set session flag for version check
      if (response.core_version || response.api_version) {
        sessionStorage.setItem('VERSION_CHECKED_FROM_LOGIN', 'true');
      }

      if (isGuestMode) {
        // Show authentication disabled notification
        toast.info(response.message || t('login.authDisabled', 'Authentication is disabled. Using guest access.'))
      } else {
        toast.success(t('login.successMessage'))
      }

      // Navigate to home page after successful login
      navigate('/')
    } catch (error) {
      console.error('Login failed...', error)
      toast.error(t('login.errorInvalidCredentials'))

      // Clear any existing auth state
      useAuthStore.getState().logout()
      // Clear local storage
      clearAccessToken()
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="fixed right-3 bottom-3 flex h-[min(calc(100vh-1.5rem),660px)] w-[min(calc(100vw-1.5rem),380px)] items-start justify-center overflow-y-auto rounded-b-lg rounded-t-[20px] bg-gradient-to-br from-emerald-50 to-teal-100 p-4 dark:from-gray-900 dark:to-gray-800 sm:right-4 sm:bottom-4 sm:w-[380px] sm:p-5">
      <div className="absolute top-3 right-3 flex items-center gap-2">
        <AppSettings className="bg-white/30 dark:bg-gray-800/30 backdrop-blur-sm rounded-md" />
      </div>
      <Card className="mt-6 w-full rounded-lg shadow-md">
        <CardHeader className="flex items-center justify-center space-y-2 px-5 pt-5 pb-5">
          <div className="flex flex-col items-center space-y-3">
            <div className="flex items-center gap-2">
              <img src="logo.svg" alt="LightRAG Logo" className="h-10 w-10" />
              <ZapIcon className="size-8 text-emerald-400" aria-hidden="true" />
            </div>
            <div className="text-center space-y-2">
              <h1 className="text-2xl font-bold tracking-tight">LightRAG</h1>
              <p className="text-muted-foreground text-xs leading-5">
                {t('login.description')}
              </p>
            </div>
          </div>
        </CardHeader>
        <CardContent className="px-5 pb-5">
          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="space-y-2">
              <label htmlFor="username-input" className="text-sm font-medium">
                {t('login.username')}
              </label>
              <Input
                id="username-input"
                placeholder={t('login.usernamePlaceholder')}
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                required
                className="h-10 w-full"
              />
            </div>
            <div className="space-y-2">
              <label htmlFor="password-input" className="text-sm font-medium">
                {t('login.password')}
              </label>
              <Input
                id="password-input"
                type="password"
                placeholder={t('login.passwordPlaceholder')}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                className="h-10 w-full"
              />
            </div>
            <Button
              type="submit"
              className="mt-1 h-10 w-full text-sm font-medium"
              disabled={loading}
            >
              {loading ? t('login.loggingIn') : t('login.loginButton')}
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  )
}

export default LoginPage
