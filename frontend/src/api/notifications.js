import { apiClient } from './client'

export async function fetchNotificationPreferences() {
  const response = await apiClient.get('/notifications/preferences')
  return response.data
}

export async function saveNotificationPreferences(payload) {
  const response = await apiClient.put('/notifications/preferences', payload)
  return response.data
}

export async function fetchUpcomingReminders(params = {}) {
  const cleanParams = Object.fromEntries(
    Object.entries(params).filter(([, value]) => value !== '' && value !== null && value !== undefined)
  )
  const response = await apiClient.get('/notifications/upcoming', { params: cleanParams })
  return response.data
}

export async function fetchNotificationHistory(limit = 100) {
  const response = await apiClient.get('/notifications/history', { params: { limit } })
  return response.data
}

export async function sendTestNotification(channel = 'in_app') {
  const response = await apiClient.post('/notifications/test', { channel })
  return response.data
}

export async function runReminderCheck(payload = {}) {
  const response = await apiClient.post('/notifications/check', payload)
  return response.data
}

export async function markNotificationRead(notificationId) {
  const response = await apiClient.patch(`/notifications/${notificationId}/read`)
  return response.data
}

export async function markAllNotificationsRead() {
  const response = await apiClient.post('/notifications/mark-all-read')
  return response.data
}
