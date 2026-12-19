import axios from 'axios'

export const API_BASE_URL = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/+$/, '')

// Keep the JWT access token strictly in memory (never localStorage)
let inMemoryAccessToken = null

export function getAccessToken() {
  return inMemoryAccessToken
}

export function setAccessToken(token) {
  inMemoryAccessToken = token || null
}

export function clearAccessToken() {
  inMemoryAccessToken = null
}

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 15000,
  withCredentials: true,
  headers: {
    Accept: 'application/json',
  },
})

apiClient.interceptors.request.use((config) => {
  if (inMemoryAccessToken) {
    config.headers.Authorization = `Bearer ${inMemoryAccessToken}`
  }
  return config
})

let refreshPromise = null

export async function refreshAccessToken() {
  if (!refreshPromise) {
    refreshPromise = axios
      .post(
        `${API_BASE_URL}/auth/refresh`,
        {},
        {
          withCredentials: true,
          timeout: 15000,
          headers: { Accept: 'application/json' },
        }
      )
      .then((res) => {
        const nextAccess = res.data?.access_token
        if (nextAccess) {
          setAccessToken(nextAccess)
        }
        return res.data
      })
      .finally(() => {
        refreshPromise = null
      })
  }
  return refreshPromise
}

apiClient.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error?.config
    const status = error?.response?.status
    const requestUrl = String(originalRequest?.url || '')

    if (
      status === 401 &&
      originalRequest &&
      !originalRequest._retry &&
      !requestUrl.includes('/auth/login') &&
      !requestUrl.includes('/auth/register') &&
      !requestUrl.includes('/auth/refresh') &&
      !requestUrl.includes('/auth/logout')
    ) {
      originalRequest._retry = true
      try {
        const data = await refreshAccessToken()
        if (data?.access_token) {
          originalRequest.headers.Authorization = `Bearer ${data.access_token}`
          return apiClient(originalRequest)
        }
      } catch {
        clearAccessToken()
        window.dispatchEvent(new CustomEvent('auth:expired'))
      }
    }

    return Promise.reject(error)
  }
)

export function extractApiError(error, fallbackMessage = 'An unexpected error occurred.') {
  if (!error) {
    return { kind: 'unknown', status: null, code: null, message: fallbackMessage }
  }

  if (!error.response) {
    if (error.code === 'ECONNABORTED') {
      return {
        kind: 'timeout',
        status: null,
        code: 'TIMEOUT',
        message: 'Request timed out while waiting for the backend or Gemini AI agent. Please click Retry.',
      }
    }
    return {
      kind: 'network',
      status: null,
      code: 'NETWORK_ERROR',
      message: `Cannot reach backend server at ${API_BASE_URL}. Please ensure FastAPI is running and CORS is enabled.`,
    }
  }

  const { status, data } = error.response
  const code = typeof data?.code === 'string' ? data.code : null

  let detailMessage = fallbackMessage
  if (typeof data?.detail === 'string') {
    detailMessage = data.detail
  } else if (Array.isArray(data?.detail)) {
    detailMessage = data.detail
      .map((item) => {
        const loc = Array.isArray(item.loc) ? item.loc.slice(1).join('.') : ''
        return loc ? `${loc}: ${item.msg}` : item.msg
      })
      .filter(Boolean)
      .join(' | ')
  } else if (typeof data?.message === 'string') {
    detailMessage = data.message
  }

  return {
    kind: status === 401 || status === 403 ? 'auth' : 'api',
    status,
    code,
    message: detailMessage || fallbackMessage,
  }
}

export async function checkBackendHealth() {
  const response = await apiClient.get('/health')
  return response.data
}
