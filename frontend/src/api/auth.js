import { apiClient, refreshAccessToken } from './client'

export async function registerUser({ name, email, password }) {
  const response = await apiClient.post('/auth/register', {
    name: name.trim(),
    email: email.trim().toLowerCase(),
    password,
  })
  return response.data
}

export async function loginUser({ email, password }) {
  const response = await apiClient.post('/auth/login', {
    email: email.trim().toLowerCase(),
    password,
  })
  return response.data
}

export async function fetchCurrentUser() {
  const response = await apiClient.get('/auth/me')
  return response.data
}

export async function refreshSession() {
  return refreshAccessToken()
}

export async function logoutUser() {
  await apiClient.post('/auth/logout')
}
