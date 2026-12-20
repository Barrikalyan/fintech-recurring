import { apiClient } from './client'

export async function fetchOrchestratorInsights(uploadId = null) {
  const params = {}
  if (uploadId) params.upload_id = uploadId
  const response = await apiClient.get('/orchestrator/insights', {
    params,
    timeout: 60000,
  })
  return response.data
}

export async function runOrchestratorInvestigation({
  query,
  uploadId = null,
  enableTavily = true,
}) {
  const payload = {
    query,
    upload_id: uploadId || null,
    enable_tavily: enableTavily,
  }
  const response = await apiClient.post('/orchestrator/investigate', payload, {
    timeout: 60000,
  })
  return response.data
}
