import { useCallback, useEffect, useState } from 'react'
import { api, ApiError, type Room, type Task } from './api'
import { notes, today, when } from './format'
import { Check } from './icons'

const REFRESH_MS = 15_000

type Work = { room: Room; task: Task }

/** What a housekeeper sees on their phone: their own work first, then work nobody has taken. */
export default function CleanerView({ name, onSwitch }: { name: string; onSwitch: () => void }) {
  const [rooms, setRooms] = useState<Room[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState<number | null>(null) // id of the task being changed
  const [toast, setToast] = useState<string | null>(null)

  const load = useCallback(async () => {
    try {
      setRooms(await api.rooms())
      setError(null)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Something went wrong. Try again.')
    }
  }, [])

  useEffect(() => {
    load()
    const timer = setInterval(load, REFRESH_MS)
    window.addEventListener('focus', load)
    return () => {
      clearInterval(timer)
      window.removeEventListener('focus', load)
    }
  }, [load])

  useEffect(() => {
    if (!toast) return
    const timer = setTimeout(() => setToast(null), 3500)
    return () => clearTimeout(timer)
  }, [toast])

  async function run(taskId: number, action: () => Promise<unknown>, message: string) {
    setBusy(taskId)
    try {
      await action()
      setToast(message)
    } catch (e) {
      setToast(e instanceof ApiError ? e.message : 'Something went wrong. Try again.')
    } finally {
      setBusy(null)
      load()
    }
  }

  // Notes ("skip cleaning today") are information, not work, so they are shown on the room instead.
  const work: Work[] = (rooms ?? []).flatMap((room) =>
    room.open_tasks.filter((t) => t.kind !== 'note').map((task) => ({ room, task })))
  const mine = work.filter((w) => w.task.assignee === name)
  const free = work.filter((w) => !w.task.assignee)

  return (
    <div className="page narrow">
      <header className="board-header">
        <div className="stack-4">
          <h1>{name}'s rooms</h1>
          <span className="muted small">{today()}</span>
        </div>
        <button className="link" onClick={onSwitch}>Switch</button>
      </header>

      {error && rooms && (
        <div className="inline-error" role="alert">{error} <button className="link" onClick={load}>Try again</button></div>
      )}

      {!rooms && error ? (
        <div className="panel error-panel" role="alert">
          <strong>Couldn't load your rooms</strong>
          <p className="muted">{error}</p>
          <button className="primary" onClick={load}>Try again</button>
        </div>
      ) : !rooms ? (
        <ul className="room-list" aria-busy="true" aria-label="Loading rooms">
          {[0, 1].map((i) => <li key={i} className="skeleton-row"><span /><span /></li>)}
        </ul>
      ) : (
        <>
          <section className="stack-10" aria-labelledby="mine">
            <h2 id="mine" className="section-title">To do <span className="tab-count">{mine.length}</span></h2>
            {mine.length === 0 ? (
              <div className="panel empty">
                <span className="muted">Nothing assigned</span>
              </div>
            ) : (
              mine.map(({ room, task }) => (
                <article key={task.id} className="card stack-12 work">
                  <div className="work-head">
                    <span className="room-number">{room.number}</span>
                    <div className="stack-4">
                      <strong className="text-17">{task.title}</strong>
                      <span className="muted small">{detail(room, task)}</span>
                    </div>
                  </div>
                  {room.arriving_today && task.kind === 'cleaning' && (
                    <span className="pill occupied self-start">Guest arriving today</span>
                  )}
                  {notes(room).map((n) => <p key={n.id} className="reason">Guest note: {n.title}</p>)}
                  {task.guest_text && (
                    <details className="small">
                      <summary>What the guest wrote</summary>
                      <p className="quote">{task.guest_text}</p>
                    </details>
                  )}
                  <button
                    className={task.kind === 'cleaning' ? 'primary green' : 'primary'}
                    disabled={busy === task.id}
                    onClick={() => run(task.id, () => api.complete(task.id),
                      task.kind === 'cleaning' ? `Room ${room.number} is ready` : 'Done')}
                  >
                    <Check size={22} /> {task.kind === 'cleaning' ? 'Mark cleaned' : 'Mark done'}
                  </button>
                </article>
              ))
            )}
          </section>

          <section className="stack-10" aria-labelledby="free">
            <h2 id="free" className="section-title">Unassigned <span className="tab-count">{free.length}</span></h2>
            {free.length === 0 ? (
              <div className="panel empty">
                <span className="muted">Nothing unassigned</span>
              </div>
            ) : (
              <ul className="room-list">
                {free.map(({ room, task }) => (
                  <li key={task.id} className="free-row">
                    <span className="room-number">{room.number}</span>
                    <span className="room-lines">
                      <strong>{task.title}</strong>
                      <span className="muted">{detail(room, task)}</span>
                    </span>
                    <button
                      className="secondary take"
                      disabled={busy === task.id}
                      onClick={() => run(task.id, () => api.take(task.id, name), `Room ${room.number} is yours`)}
                    >
                      Take
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}
      {toast && <div className="toast" role="status">{toast}</div>}
    </div>
  )
}

function detail(room: Room, task: Task): string {
  if (task.kind === 'cleaning') return `Checked out ${when(room.status_changed_at)}`
  return `Requested ${when(task.created_at)}`
}
