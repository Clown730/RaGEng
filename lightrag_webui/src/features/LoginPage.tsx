import { useState, useEffect, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuthStore } from '@/stores/state'
import { useSettingsStore } from '@/stores/settings'
import { loginToServer, getAuthStatus, refreshServerSession } from '@/api/lightrag'
import { clearAccessToken, getRefreshToken, setRefreshToken } from '@/lib/authTokens'
import { isElectronRuntime } from '@/lib/runtimeConfig'
import { toast } from 'sonner'
import { useTranslation } from 'react-i18next'
import Input from '@/components/ui/Input'
import Button from '@/components/ui/Button'
import { LoaderCircle, LockKeyholeIcon, UserIcon } from 'lucide-react'
import AppSettings from '@/components/AppSettings'
import { backendBaseUrl } from '@/lib/constants'
import logoUrl from '../../../resources/Logo/9e_Logo_square.png'

const LoginStartupScreen = () => (
  <div className="bg-background text-foreground flex h-screen w-screen items-center justify-center">
    <div className="neo-raised flex flex-col items-center gap-3 rounded-3xl px-8 py-7 text-center">
      <LoaderCircle className="size-5 animate-spin text-emerald-500" aria-hidden="true" />
      <div className="space-y-1">
        <p className="text-sm font-semibold">Connecting to 9E</p>
        <p className="text-muted-foreground text-xs">
          {backendBaseUrl || 'No backend URL is configured.'}
        </p>
      </div>
    </div>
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
    <div className="bg-background text-foreground relative min-h-screen w-screen">
      <div className="absolute top-4 right-4 z-20">
        <AppSettings className="neo-raised text-foreground rounded-full border-none bg-transparent hover:bg-transparent" />
      </div>

      <main className="flex min-h-screen min-w-0 items-center justify-center px-4 py-10 sm:px-6">
        <section className="grid w-full min-w-0 max-w-5xl items-center gap-10 lg:grid-cols-[minmax(0,1fr)_400px]">
          <div className="hidden max-w-xl lg:block">
            <div className="mb-8 flex items-center gap-3">
              <div className="neo-flat flex size-12 items-center justify-center rounded-2xl p-2">
                <img src={logoUrl} alt="" className="h-full w-full object-contain" />
              </div>
              <div>
                <p className="text-sm font-semibold text-emerald-500">9E Avatar</p>
                <p className="text-muted-foreground text-xs">Private retrieval workspace</p>
              </div>
            </div>
            <h1 className="max-w-lg text-5xl font-semibold leading-tight tracking-normal">
              Sign in to your 9E knowledge graph.
            </h1>
            <p className="text-muted-foreground mt-5 max-w-md text-sm leading-6">
              Use your backend account to continue into retrieval, documents, graph inspection, and calculations.
            </p>
            <div className="text-muted-foreground mt-8 flex items-center gap-3 text-xs">
              <span className="size-2 rounded-full bg-emerald-500" aria-hidden="true" />
              <span>{backendBaseUrl || 'Backend URL not configured'}</span>
            </div>
          </div>

          <div className="neo-raised mx-auto w-[342px] max-w-[calc(100vw-2rem)] min-w-0 rounded-[2rem] p-7 sm:p-8 lg:w-[400px]">
            <div className="mb-7 flex flex-col items-center text-center">
              <div className="neo-flat mb-4 flex size-20 items-center justify-center rounded-2xl p-2">
                <img src={logoUrl} alt="9E logo" className="h-full w-full object-contain" />
              </div>
              <h1 className="text-2xl font-semibold tracking-normal">9E Avatar</h1>
              <p className="text-muted-foreground mt-2 max-w-[19rem] text-sm leading-5">
                {t('login.description')}
              </p>
            </div>

            <form onSubmit={handleSubmit} className="space-y-5">
              <div className="space-y-2">
                <label htmlFor="username-input" className="text-foreground text-sm font-medium">
                  {t('login.username')}
                </label>
                <div className="neo-inset flex items-center gap-2 rounded-full px-4">
                  <UserIcon className="text-muted-foreground size-4 shrink-0" aria-hidden="true" />
                  <Input
                    id="username-input"
                    placeholder={t('login.usernamePlaceholder')}
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    required
                    className="h-11 w-full border-none bg-transparent px-0 shadow-none focus-visible:ring-0"
                  />
                </div>
              </div>
              <div className="space-y-2">
                <label htmlFor="password-input" className="text-foreground text-sm font-medium">
                  {t('login.password')}
                </label>
                <div className="neo-inset flex items-center gap-2 rounded-full px-4">
                  <LockKeyholeIcon className="text-muted-foreground size-4 shrink-0" aria-hidden="true" />
                  <Input
                    id="password-input"
                    type="password"
                    placeholder={t('login.passwordPlaceholder')}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    required
                    className="h-11 w-full border-none bg-transparent px-0 shadow-none focus-visible:ring-0"
                  />
                </div>
              </div>
              <Button
                type="submit"
                variant="ghost"
                className="neo-raised mt-2 h-11 w-full rounded-full bg-emerald-500 text-sm font-semibold text-zinc-950 hover:bg-emerald-400 hover:text-zinc-950 focus-visible:ring-emerald-300 disabled:bg-emerald-500/70"
                disabled={loading}
              >
                {loading ? (
                  <>
                    <LoaderCircle className="size-4 animate-spin" aria-hidden="true" />
                    {t('login.loggingIn')}
                  </>
                ) : (
                  <>
                    <LockKeyholeIcon className="size-4" aria-hidden="true" />
                    {t('login.loginButton')}
                  </>
                )}
              </Button>
            </form>

            <p className="text-muted-foreground mt-5 text-center text-xs leading-5">
              {backendBaseUrl || 'Set a backend URL before signing in.'}
            </p>
          </div>
        </section>
      </main>
    </div>
  )
}

export default LoginPage
