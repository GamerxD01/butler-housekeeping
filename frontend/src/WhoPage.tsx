import { useEffect, useState } from 'react'
import { api, ApiError } from './api'

export const MANAGER = 'Manager'

/** First screen on a new phone: pick whose view to show. The choice is remembered. */
export default function WhoPage({ onChoose }: { onChoose: (user: string) => void }) {
  const [cleaners, setCleaners] = useState<string[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = () => {
    setError(null)
    api.cleaners().then(setCleaners).catch((e) => setError(e instanceof ApiError ? e.message : 'Something went wrong.'))
  }
  useEffect(load, [])

  return (
    <main className="page narrow who">
      <h1 className="pad-x">Welcome aboard</h1>

      <button className="choice" onClick={() => onChoose(MANAGER)}>
        <span className="choice-name">Manager</span>
      </button>
      {error && (
        <div className="panel error-panel" role="alert">
          <strong>Couldn't load names</strong>
          <p className="muted">{error}</p>
          <button className="primary" onClick={load}>Try again</button>
        </div>
      )}
      {!cleaners && !error && <p className="muted pad-x" aria-busy="true">Loading…</p>}
      <div className="choice-grid">
        {cleaners?.map((name) => (
          <button key={name} className="choice" onClick={() => onChoose(name)}>
            <span className="choice-name">{name}</span>
          </button>
        ))}
      </div>
    </main>
  )
}
