import { useEffect, useState } from 'react'
import { api, ApiError, type GuestRequest, type Room } from './api'
import { Check } from './icons'

/** What a guest sees after scanning the code in their room: one box to ask for something. */
export default function GuestPage({ roomNumber }: { roomNumber: string }) {
  const [room, setRoom] = useState<Room | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [sent, setSent] = useState<GuestRequest | null>(null)

  useEffect(() => {
    api.room(roomNumber).then(setRoom).catch((e) => setLoadError(e instanceof ApiError ? e.message : 'Something went wrong.'))
  }, [roomNumber])

  async function send(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      setSent(await api.sendRequest(roomNumber, text))
      setText('')
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Something went wrong. Try again.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="guest">
      <div className="stack-6">
        <span className="muted">Room {roomNumber}</span>
        <h1>What can we bring or change for you?</h1>
      </div>

      {loadError && <p className="form-error" role="alert">{loadError}</p>}
      {!room && !loadError && <p className="muted" aria-busy="true">Loading…</p>}
      {room && room.status !== 'occupied' && (
        <p className="muted">This room has no guest checked in right now, so requests are switched off.</p>
      )}

      {room?.status === 'occupied' && !sent && (
        <form className="stack-12" onSubmit={send}>
          <label className="label" htmlFor="request">Your request</label>
          <textarea
            id="request"
            className="input"
            rows={5}
            maxLength={1000}
            value={text}
            placeholder="For example: two more pillows, and please clean after 2 pm"
            onChange={(e) => setText(e.target.value)}
          />
          <button className="primary" disabled={busy || !text.trim()}>
            {busy ? 'Sending…' : 'Send to housekeeping'}
          </button>
          {error && <p className="form-error" role="alert">{error}</p>}
          <p className="muted small">A member of staff reads anything we're not sure about.</p>
        </form>
      )}

      {sent && (
        <div className="stack-16" role="status">
          <div className="sent-head">
            <span className="sent-icon"><Check /></span>
            <strong>{sent.status === 'processed' ? "Sent. Here's what we noted:" : 'Sent. A member of staff will read your message.'}</strong>
          </div>
          {sent.tasks.length > 0 && (
            <ul className="sent-list">
              {sent.tasks.map((t) => (
                <li key={t.id}>{t.title}<span className="muted small">{t.kind === 'note' ? 'Note' : 'Request'}</span></li>
              ))}
            </ul>
          )}
          <button className="secondary" onClick={() => setSent(null)}>Ask for something else</button>
        </div>
      )}
    </main>
  )
}
