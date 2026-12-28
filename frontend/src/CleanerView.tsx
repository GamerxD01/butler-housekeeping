import { useCallback, useEffect, useState } from 'react'
import { api, ApiError, type Notice, type QueueItem, type Room, type Task } from './api'
import { REASONS, countdown, freeTask, groupAttention, notes, today, when } from './format'
import { Check } from './icons'

const REFRESH_MS = 15_000
type Tab = 'queue' | 'attention'

/** What a housekeeper sees on their phone: their queue in the order to do it, and what needs attention now. */
export default function CleanerView({ name, onSwitch }: { name: string; onSwitch: () => void }) {
  const [tab, setTab] = useState<Tab>('queue')
  const [queue, setQueue] = useState<QueueItem[] | null>(null)
  const [attention, setAttention] = useState<Room[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState<number | null>(null) // id of the task being changed
  const [toast, setToast] = useState<string | null>(null)
  const [notices, setNotices] = useState<Notice[]>([])
  const [asking, setAsking] = useState(false)
  const [onDuty, setOnDuty] = useState(true)

  const load = useCallback(async () => {
    try {
      const [jobs, urgent, news, team] = await Promise.all([
        api.queue(name), api.attention({ cleaner: name }), api.notices(name), api.cleaners()])
      setOnDuty(team.find((c) => c.name === name)?.on_duty ?? true)
      setQueue(jobs)
      setAttention(urgent)
      setNotices(news)
      setError(null)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Something went wrong. Try again.')
    }
  }, [name])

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

  async function askForWork() {
    setAsking(true)
    try {
      const jobs = await api.nextJob(name)
      setQueue(jobs)
      setToast(jobs.length ? `Room ${jobs[0].room.number} is yours` : 'Nothing is waiting right now')
    } catch (e) {
      setToast(e instanceof ApiError ? e.message : 'Something went wrong. Try again.')
    } finally {
      setAsking(false)
      load()
    }
  }

  async function dismiss(id: number) {
    setNotices((all) => all.filter((n) => n.id !== id))
    await api.noticeSeen(id).catch(() => null)
  }

  const done = (task: Task, room: Room) =>
    run(task.id, () => api.complete(task.id, { actor: name }), task.kind === 'cleaning' ? `Room ${room.number} is ready` : 'Done')

  return (
    <div className="page narrow">
      <header className="board-header">
        <div className="stack-4">
          <h1>{name}</h1>
          <span className="muted small">{today()}</span>
        </div>
        <button className="link" onClick={onSwitch}>Switch</button>
      </header>

      {!onDuty && (
        <div className="notice" role="status">
          <span>You're marked as gone for the day, so no new rooms come to you.</span>
          <button className="secondary small-button" onClick={() => api.onShift(name).then(load).catch(() => null)}>I'm back</button>
        </div>
      )}
      {notices.map((n) => (
        <div key={n.id} className="notice" role="status">
          <span>{n.text}</span>
          <button className="secondary small-button" onClick={() => dismiss(n.id)}>Got it</button>
        </div>
      ))}

      <nav className="tabs" aria-label="Views">
        <button aria-pressed={tab === 'queue'} onClick={() => setTab('queue')}>
          My queue {queue && <span className="tab-count">{queue.length}</span>}
        </button>
        <button aria-pressed={tab === 'attention'} onClick={() => setTab('attention')}>
          Needs attention {attention?.length ? <span className="badge">{attention.length}</span> : null}
        </button>
      </nav>

      {error && (queue ? (
        <div className="inline-error" role="alert">{error} <button className="link" onClick={load}>Try again</button></div>
      ) : (
        <div className="panel error-panel" role="alert">
          <strong>Couldn't load your work</strong>
          <p className="muted">{error}</p>
          <button className="primary" onClick={load}>Try again</button>
        </div>
      ))}

      {!queue && !error && (
        <ul className="room-list" aria-busy="true" aria-label="Loading">
          {[0, 1].map((i) => <li key={i} className="skeleton-row"><span /><span /></li>)}
        </ul>
      )}

      {tab === 'queue' && queue && (
        queue.length === 0 ? (
          <div className="panel empty">
            <span className="muted">Nothing assigned</span>
            <button className="primary" disabled={asking} onClick={askForWork}>Get the next job</button>
          </div>
        ) : (
          <ol className="queue">
            {queue.map(({ task, room }) => <Job key={task.id} task={task} room={room} busy={busy === task.id} onDone={() => done(task, room)} />)}
          </ol>
        )
      )}

      {tab === 'attention' && attention && (
        attention.length === 0 ? (
          <div className="panel empty"><span className="muted">Nothing needs attention</span></div>
        ) : (
          <div className="stack-10">
            {groupAttention(attention).map((section) => (
              <section key={section.key} className="attention-section" aria-label={section.label}>
                <h3 className="section-label">{section.label} <span className="muted">{section.rooms.length}</span></h3>
                <ul className="queue">
                  {section.rooms.map((room) => {
                    const mine = room.open_tasks.find((t) => t.kind !== 'note' && t.assignee === name)
                    const free = freeTask(room)
                    const task = mine ?? free
                    return (
                      <li key={room.number} className={room.priority !== 'normal' ? 'job priority-job' : 'job'}>
                        <JobHead room={room} title={task?.title ?? 'Needs attention'} />
                        <div className="row-wrap">
                          {room.reasons.filter((r) => r !== 'priority').map((r) => <span key={r} className={`why ${r}`}>{REASONS[r] ?? r}</span>)}
                        </div>
                        {mine ? (
                          <button className="primary green" disabled={busy === mine.id} onClick={() => done(mine, room)}>
                            <Check size={22} /> {mine.kind === 'cleaning' ? 'Mark cleaned' : 'Mark done'}
                          </button>
                        ) : free ? (
                          <button className="primary" disabled={busy === free.id}
                            onClick={() => run(free.id, () => api.take(free.id, name), `Room ${room.number} is yours`)}>
                            Take room {room.number}
                          </button>
                        ) : null}
                      </li>
                    )
                  })}
                </ul>
              </section>
            ))}
          </div>
        )
      )}
      {toast && <div className="toast" role="status">{toast}</div>}
    </div>
  )
}

function JobHead({ room, title }: { room: Room; title: string }) {
  const due = room.deadline ? countdown(room.deadline) : null
  return (
    <div className="work-head">
      <span className="room-number">{room.number}</span>
      <div className="stack-4">
        {room.priority !== 'normal' && (
          <span className="pill urgent self-start">{room.priority === 'urgent' ? 'Urgent' : 'High priority'}{room.priority_reason ? `: ${room.priority_reason}` : ''}</span>
        )}
        <strong className="text-17">{title}</strong>
        {due ? <span className={due.late ? 'due late' : 'due'}>{due.text}</span>
          : <span className="muted small">{room.status === 'dirty' ? `Checked out ${when(room.status_changed_at)}` : `Floor ${room.floor}`}</span>}
      </div>
    </div>
  )
}

/** One job in the queue, with one big button. Priority jobs are marked and sit at the top. */
function Job({ task, room, busy, onDone }: { task: Task; room: Room; busy: boolean; onDone: () => void }) {
  return (
    <li className={room.priority !== 'normal' ? 'job priority-job' : 'job'}>
      <JobHead room={room} title={task.title} />
      {room.arriving_today && task.kind === 'cleaning' && <span className="pill occupied self-start">Guest arriving today</span>}
      {notes(room).map((n) => <p key={n.id} className="reason-line">Guest note: {n.title}</p>)}
      {task.guest_text && (
        <details className="small">
          <summary>What the guest wrote</summary>
          <p className="quote">{task.guest_text}</p>
        </details>
      )}
      <button className={task.kind === 'cleaning' ? 'primary green' : 'primary'} disabled={busy} onClick={onDone}>
        <Check size={22} /> {task.kind === 'cleaning' ? 'Mark cleaned' : 'Mark done'}
      </button>
    </li>
  )
}
