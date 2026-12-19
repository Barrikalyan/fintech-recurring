import { apiClient } from './client'

export async function fetchOptimizationReport(useLlm = false, uploadId = null) {
  const params = { use_llm: useLlm }
  if (uploadId) params.upload_id = uploadId
  const response = await apiClient.get('/optimization', { params })
  return response.data
}

export async function runOptimizationAnalysis(payload = {}) {
  const response = await apiClient.post('/optimization/analyze', payload, { timeout: 60000 })
  return response.data
}

export async function fetchOptimizationPreferences() {
  const response = await apiClient.get('/optimization/preferences')
  return response.data
}

export async function saveOptimizationPreferences(payload) {
  const response = await apiClient.put('/optimization/preferences', payload)
  return response.data
}
