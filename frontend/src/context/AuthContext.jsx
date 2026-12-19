import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import toast from 'react-hot-toast'
import { fetchCurrentUser, loginUser, logoutUser, refreshSession, registerUser } from '../api/auth'
import {
  checkBackendHealth,
  clearAccessToken,
  extractApiError,
  getAccessToken,
  setAccessToken,
} from '../api/client'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [isInitializing, setIsInitializing] = useState(true)
  const [backendHealth, setBackendHealth] = useState({
    status: 'checking',
    database: 'unknown',
    error: null,
  })

  const refreshHealth = useCallback(async () => {
    try {
      const data = await checkBackendHealth()
      setBackendHealth({
        status: data?.status === 'ok' ? 'online' : 'degraded',
        database: data?.database || 'unknown',
        error: null,
      })
      return data
    } catch (err) {
      const parsed = extractApiError(err, 'Backend health check failed.')
      setBackendHealth({
        status: 'offline',
        database: 'disconnected',
        error: parsed.message,
      })
      return null
    }
  }, [])

  useEffect(() => {
    let active = true

    async function bootstrap() {
      await refreshHealth()
      try {
        // Restore session silently via httpOnly refresh_token cookie if present
        const refreshed = await refreshSession()
        if (refreshed?.access_token) {
          const profile = await fetchCurrentUser()
          if (active) setUser(profile)
        }
      } catch {
        clearAccessToken()
        if (active) setUser(null)
      } finally {
        if (active) setIsInitializing(false)
      }
    }

    bootstrap()

    const handleExpired = () => {
      clearAccessToken()
      setUser(null)
      toast.error('Your session expired. Please sign in again.')
    }
    window.addEventListener('auth:expired', handleExpired)
    return () => {
      active = false
      window.removeEventListener('auth:expired', handleExpired)
    }
  }, [refreshHealth])

  const login = useCallback(async ({ email, password }) => {
    const data = await loginUser({ email, password })
    const accessToken = data?.access_token

    if (!accessToken) {
      throw new Error('Backend login response did not include an access_token.')
    }

    setAccessToken(accessToken)
    if (data?.user) {
      setUser(data.user)
      return data.user
    }

    const profile = await fetchCurrentUser()
    setUser(profile)
    return profile
  }, [])

  const register = useCallback(async ({ name, email, password }) => {
    return registerUser({ name, email, password })
  }, [])

  const logout = useCallback(async () => {
    try {
      await logoutUser()
    } catch {
      // Clear local in-memory state even if server call fails
    } finally {
      clearAccessToken()
      setUser(null)
    }
  }, [])

  const value = {
    user,
    isAuthenticated: Boolean(user && getAccessToken()),
    isInitializing,
    backendHealth,
    refreshHealth,
    login,
    register,
    logout,
  }

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) {
    throw new Error('useAuth must be used inside an AuthProvider.')
  }
  return ctx
}
