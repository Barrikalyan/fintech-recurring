import apiClient from "./api";

export async function fetchNotificationPreferences() {
  const { data } = await apiClient.get("/notifications/preferences");
  return data;
}

export async function saveNotificationPreferences(preferences) {
  const { data } = await apiClient.put("/notifications/preferences", preferences);
  return data;
}

export async function fetchNotificationHistory(limit = 200) {
  const { data } = await apiClient.get("/notifications/history", { params: { limit } });
  return data;
}

export async function fetchUpcomingReminders() {
  const { data } = await apiClient.get("/notifications/upcoming");
  return data;
}

export async function sendTestNotification(channel) {
  const { data } = await apiClient.post("/notifications/test", { channel });
  return data;
}

export async function runReminderCheck(dry_run = false) {
  const { data } = await apiClient.post("/notifications/check", { dry_run });
  return data;
}
