import { useState, useEffect } from 'react'
import { fetchHealth, type HealthStatus } from './api/client'
import './App.css'

export default function App() {
  const [health, setHealth] = useState<HealthStatus | null>(null)
  const [loading, setLoading] = useState<boolean>(true)
  const [error, setError] = useState<string | null>(null)

  const loadHealth = async () => {
    setLoading(true)
    setError(null)
    try {
      const data = await fetchHealth()
      setHealth(data)
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : 'Unknown error occurred'
      setError(message)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadHealth()
  }, [])

  return (
    <div className="container">
      <header className="header">
        <h1>SATIM Payment Anomaly Intelligence</h1>
        <p className="subtitle">TechnoCraft 2026 Hackathon Foundation</p>
      </header>

      <main className="card">
        <h2>Backend System Health</h2>

        {loading && (
          <div className="status-box loading">
            <span className="spinner"></span>
            <p>Checking backend health at <code>/api/health</code>...</p>
          </div>
        )}

        {error && (
          <div className="status-box error">
            <p><strong>Connection Error:</strong> {error}</p>
            <p className="hint">Ensure the FastAPI backend server is running on port 8000.</p>
            <button className="btn" onClick={loadHealth}>Retry Connection</button>
          </div>
        )}

        {!loading && !error && health && (
          <div className="status-box success">
            <div className="badge">OPERATIONAL</div>
            <div className="metric">
              <span className="label">Status:</span>
              <span className="value">{health.status}</span>
            </div>
            <div className="metric">
              <span className="label">Data As Of:</span>
              <span className="value">{health.data_as_of}</span>
            </div>
            <button className="btn" onClick={loadHealth}>Refresh</button>
          </div>
        )}
      </main>
    </div>
  )
}
