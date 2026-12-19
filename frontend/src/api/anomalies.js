import { apiClient } from './client'

export async function fetchAnomalies(params = {}) {
  const cleanParams = Object.fromEntries(
    Object.entries(params).filter(([, value]) => value !== '' && value !== null && value !== undefined)
  )
  const response = await apiClient.get('/anomalies', { params: cleanParams, timeout: 30000 })
  return response.data
}

export async function exportAnomalyReport(format = 'csv', uploadId = null) {
  const safeFormat = format === 'pdf' ? 'pdf' : 'csv'
  const params = { format: safeFormat }
  if (uploadId) params.upload_id = uploadId

  const response = await apiClient.get('/anomalies/reports/export', {
    params,
    responseType: 'blob',
    timeout: 60000,
  })

  const mimeType = safeFormat === 'pdf' ? 'application/pdf' : 'text/csv;charset=utf-8'
  const blob = new Blob([response.data], { type: mimeType })
  const url = window.URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.setAttribute('download', `anomaly_detection_report.${safeFormat}`)
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.URL.revokeObjectURL(url)
}

export async function investigateAnomaly(alertPayload) {
  const response = await apiClient.post('/anomalies/investigate', alertPayload, {
    timeout: 60000,
  })
  return response.data
}
