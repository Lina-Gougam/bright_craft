export interface HealthStatus {
  status: string
  data_as_of: string
}

export async function fetchHealth(): Promise<HealthStatus> {
  const response = await fetch('/api/health')
  if (!response.ok) {
    throw new Error(`API health check failed with status ${response.status}`)
  }
  return response.json()
}
