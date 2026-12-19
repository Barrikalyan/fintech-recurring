const API_BASE = '/api'

async function request(path, options = {}) {
  let response
  try {
    response = await fetch(`${API_BASE}${path}`, options)
  } catch {
    throw new Error('Cannot reach the Module 3 backend. Start the FastAPI server at http://127.0.0.1:8000 and try again.')
  }
  if (!response.ok) {
    let detail = `The backend returned HTTP ${response.status}. Check the FastAPI server logs.`
    try {
      const body = await response.json()
      detail = body.detail || detail
    } catch {
      // Reverse proxies can return HTML instead of the API's JSON error body.
    }
    throw new Error(typeof detail === 'string' ? detail : JSON.stringify(detail))
  }
  return response
}

export async function getSummary() {
  const response = await request('/summary')
  return response.json()
}

export async function getTransactions(params = {}) {
  const query = new URLSearchParams(
    Object.entries(params).filter(([, value]) => value && value !== 'All'),
  )
  const response = await request(`/transactions${query.size ? `?${query}` : ''}`)
  return response.json()
}

export async function getAlerts(params = {}) {
  const query = new URLSearchParams(
    Object.entries(params).filter(([, value]) => value && value !== 'All'),
  )
  const response = await request(`/alerts${query.size ? `?${query}` : ''}`)
  return response.json()
}

export async function uploadTransactions(file) {
  const formData = new FormData()
  formData.append('file', file)
  const response = await request('/transactions/upload', {
    method: 'POST',
    body: formData,
  })
  return response.json()
}

export async function analyzeTransactions() {
  const response = await request('/analyze', { method: 'POST' })
  return response.json()
}

export async function investigateAlert(detectionId, detectionType) {
  const response = await request('/agent/investigate', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ detection_id: detectionId, detection_type: detectionType }),
  })
  return response.json()
}

export async function clearData() {
  const response = await request('/transactions', { method: 'DELETE' })
  return response.json()
}

export function downloadReport(format = 'csv', reportType = 'alerts') {
  window.open(`/api/reports/export?format=${format}&report_type=${reportType}`, '_blank')
}
