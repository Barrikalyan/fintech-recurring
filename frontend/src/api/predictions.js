import { apiClient } from './client'

export async function fetchUpcomingPredictions(params = {}) {
  const cleanParams = Object.fromEntries(
    Object.entries(params).filter(([, value]) => value !== '' && value !== null && value !== undefined)
  )
  const response = await apiClient.get('/predictions/upcoming', { params: cleanParams })
  return response.data
}

export async function generatePredictions(payload = {}) {
  const response = await apiClient.post('/predictions/generate', payload, { timeout: 60000 })
  return response.data
}
