import { useCallback, useEffect, useState } from 'react'
import { api, ApiError, type GuestRequest } from './api'
import { when } from './format'
import { Alert, Back } from './icons'

type Props = { onBack: () => void; onChanged: (message?: string) => void }

/** Guest requests the assistant could not handle on its own. A person decides what happens. */
export default function ReviewPage({ onBack, onChanged }: Props) {
  const [items, setItems] = useState<GuestRequest[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    try {
      setItems(await api.requestsToReview())
      setError(null)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Something went wrong. Try again.')
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const done = (message: string) => {
    onChanged(message)
    load()
  }

  return (
    <div className="page narrow">
      <button className="back" onClick={onBack}><Back /> Board</button>
      <div className="stack-6 pad-x">
        <h1>Guest requests to check</h1>
        <p className="muted">These couldn't be turned into tasks on their own. Read what the guest wrote and decide.</p>
      </div>

      {error && !items && (
        <div className="panel error-panel" role="alert">
          <strong>Couldn't load requests</strong>
          <p className="muted">{error}</p>
          <button className="primary" onClick={load}>Try again</button>
        </div>
      )}
      {!items && !error && <p className="muted pad-x" aria-busy="true">Loading…</p>}
      {items?.length === 0 && (
        <div className="panel empty">
          <strong>Nothing to check</strong>
          <p className="muted">Requests the assistant isn't sure about show up here.</p>
        </div>
      )}
      <ul className="review-list">
        {items?.map((request) => <ReviewCard key={request.id} request={request} onDone={done} />)}
      </ul>
    </div>
  )
}

function ReviewCard({ request, onDone }: { request: GuestRequest; onDone: (message: string) => void }) {
  const [adding, setAdding] = useState(false)
  const [title, setTitle] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function run(action: () => Promise<GuestRequest>, message: (r: GuestRequest) => string) {
    setBusy(true)
    setError(null)
    try {
      onDone(message(await action()))
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Something went wrong. Try again.')
    } finally {
      setBusy(false)
    }
  }

  const room = request.room_number
  return (
    <li className="card stack-12">
      <div className="spread">
        <span className="review-room">{room}</span>
        <span className="muted small">{when(request.created_at)}</span>
      </div>
      <blockquote className="quote">{request.text}</blockquote>
      {request.reason && (
        <p className="reason"><Alert /> {request.reason}</p>
      )}
      {request.tasks.length > 0 && (
        <p className="muted small">Already on the board: {request.tasks.map((t) => t.title).join(', ')}.</p>
      )}

      {adding ? (
        <form
          className="stack-10"
          onSubmit={(e) => {
            e.preventDefault()
            run(() => api.addTask(request.id, title), () => `Task added to room ${room}`)
          }}
        >
          <label className="label" htmlFor={`task-${request.id}`}>What needs doing?</label>
          <input
            id={`task-${request.id}`}
            className="input"
            value={title}
            maxLength={120}
            required
            autoFocus
            placeholder="For example: Check the bathroom fan"
            onChange={(e) => setTitle(e.target.value)}
          />
          <div className="two-up">
            <button className="primary" disabled={busy || !title.trim()}>Add task</button>
            <button type="button" className="secondary" disabled={busy} onClick={() => setAdding(false)}>Cancel</button>
          </div>
        </form>
      ) : (
        <div className="two-up">
          <button className="primary" disabled={busy} onClick={() => setAdding(true)}>Add task</button>
          <button
            className="secondary"
            disabled={busy}
            onClick={() => run(() => api.dismiss(request.id), () => `Request from room ${room} dismissed`)}
          >
            Dismiss
          </button>
          {request.tasks.length === 0 && (
            <button
              className="secondary span-2"
              disabled={busy}
              onClick={() => run(() => api.retry(request.id), (r) =>
                r.status === 'processed' ? `Added to room ${room}` : 'Still needs a look')}
            >
              Ask the assistant again
            </button>
          )}
        </div>
      )}
      {error && <p className="form-error" role="alert">{error}</p>}
    </li>
  )
}
