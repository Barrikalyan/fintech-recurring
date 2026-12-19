import { apiClient } from './client'

export async function detectSubscriptions(options = null, uploadId = null) {
  const params = uploadId ? { upload_id: uploadId } : undefined
  const response = await apiClient.post('/subscriptions/detect', options || {}, { params })
  return response.data
}

export async function fetchSubscriptions(params = {}) {
  const cleanParams = Object.fromEntries(
    Object.entries(params).filter(([, value]) => value !== '' && value !== null && value !== undefined)
  )
  const response = await apiClient.get('/subscriptions', { params: cleanParams })
  return response.data
}

export async function fetchSubscriptionSummary(params = {}) {
  const cleanParams = Object.fromEntries(
    Object.entries(params).filter(([, value]) => value !== '' && value !== null && value !== undefined)
  )
  const response = await apiClient.get('/subscriptions/summary', { params: cleanParams })
  return response.data
}

export async function fetchMerchantSubscription(merchant) {
  const response = await apiClient.get(`/subscriptions/${encodeURIComponent(merchant)}`)
  return response.data
}
