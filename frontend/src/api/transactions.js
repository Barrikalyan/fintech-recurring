import { apiClient } from './client'

/**
 * Transactions & Statement Upload API client matching FastAPI Step 3 routes:
 * - POST /transactions/upload
 * - GET /transactions
 * - GET /transactions/summary
 * - GET /transactions/uploads
 * - DELETE /transactions/uploads/{upload_id}
 * - GET /transactions/{transaction_id}
 * - DELETE /transactions/{transaction_id}
 */

export async function fetchTransactions(params = {}) {
  const cleanParams = Object.fromEntries(
    Object.entries(params).filter(([, value]) => value !== '' && value !== null && value !== undefined)
  )
  const response = await apiClient.get('/transactions', { params: cleanParams })
  return response.data
}

export async function fetchTransactionSummary(params = {}) {
  const cleanParams = Object.fromEntries(
    Object.entries(params).filter(([, value]) => value !== '' && value !== null && value !== undefined)
  )
  const response = await apiClient.get('/transactions/summary', { params: cleanParams })
  return response.data
}

export async function fetchTransactionById(transactionId) {
  const response = await apiClient.get(`/transactions/${transactionId}`)
  return response.data
}

export async function deleteTransactionById(transactionId) {
  await apiClient.delete(`/transactions/${transactionId}`)
}

export async function uploadStatementFile(file, consent, onUploadProgress) {
  const formData = new FormData()
  formData.append('file', file)
  formData.append('consent', consent ? 'true' : 'false')

  const response = await apiClient.post('/transactions/upload', formData, {
    headers: {
      'Content-Type': 'multipart/form-data',
    },
    onUploadProgress: (progressEvent) => {
      if (onUploadProgress && progressEvent.total) {
        const pct = Math.round((progressEvent.loaded * 100) / progressEvent.total)
        onUploadProgress(pct)
      }
    },
  })
  return response.data
}

export async function fetchUploads() {
  const response = await apiClient.get('/transactions/uploads')
  return response.data
}

export async function deleteUploadById(uploadId) {
  await apiClient.delete(`/transactions/uploads/${uploadId}`)
}

export function formatMoney(amountValue, currencySymbol = '₹') {
  const numeric = Number.parseFloat(String(amountValue ?? '0'))
  if (Number.isNaN(numeric)) {
    return `${currencySymbol}0.00`
  }
  return `${currencySymbol}${numeric.toLocaleString('en-IN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`
}
