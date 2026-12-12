import { useEffect, useRef, useState } from 'react'
import { api, ApiError, type Room, type Task } from './api'
import { cleaningTask, notes, onDay, requests, when } from './format'
import { Check, Close } from './icons'

type Props = {
  room: Room
  cleaners: string[]
  onClose: () => void
  onChanged: (message?: string) => void
}

const STATUS_LABEL = { occupied: 'Occupied', dirty: 'Dirty', ready: 'Ready' }

/** Details and actions for one room, shown as a sheet from the bottom of the screen. */
export default function RoomSheet({ room, cleaners, onClose, onChanged }: Props) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    dialog.current?.showModal()
  }, [])

  /** Runs an API call, shows any error inside the sheet, and refreshes the board. */
  async function run(action: () => Promise<unknown>, message?: string, close = false) {
    setBusy(true)
    setError(null)
    try {
      await action()
      onChanged(message)
      if (close) onClose()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Something went wrong. Try again.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <dialog
      ref={dialog}
      className="sheet"
      aria-labelledby="sheet-title"
      onClose={onClose}
      onClick={(e) => e.target === dialog.current && onClose()}
    >
      <div className="sheet-body">
        <div className="grabber" aria-hidden="true" />
        <div className="sheet-head">
          <div className="stack-8">
            <h2 id="sheet-title" className="sheet-number">{room.number}</h2>
            <div className="row-wrap">
              <span className={`pill ${room.status}`}>{STATUS_LABEL[room.status]}</span>
              {room.arriving_today && room.status !== 'occupied' && <span className="pill occupied">Guest arriving today</span>}
              {room.status === 'occupied' && (
                <span className="muted">
                  {[room.guest_name, room.departs_on && `leaves ${onDay(room.departs_on)}`].filter(Boolean).join(', ')}
                </span>
              )}
            </div>
          </div>
          <button className="icon-button" aria-label="Close" onClick={onClose}><Close /></button>
        </div>

        {room.status === 'dirty' && <Dirty room={room} cleaners={cleaners} busy={busy} run={run} />}
        {room.status === 'occupied' && <Occupied room={room} cleaners={cleaners} busy={busy} run={run} />}
        {room.status === 'ready' && <Ready room={room} busy={busy} run={run} />}

        {error && <p className="form-error" role="alert">{error}</p>}
      </div>
    </dialog>
  )
}

type Run = (action: () => Promise<unknown>, message?: string, close?: boolean) => Promise<void>

function Dirty({ room, cleaners, busy, run }: { room: Room; cleaners: string[]; busy: boolean; run: Run }) {
  const task = cleaningTask(room)
  if (!task) return <p className="muted">There is no cleaning task for this room.</p>
  return (
    <>
      <div className="divided stack-4">
        <strong className="text-17">{task.title}</strong>
        <span className="muted">Added when the guest checked out at {when(task.created_at)}.</span>
      </div>
      <fieldset className="stack-10" disabled={busy}>
        <legend className="label">Who is cleaning?</legend>
        <div className="choice-grid">
          {cleaners.map((name) => (
            <button
              key={name}
              className="choice"
              aria-pressed={task.assignee === name}
              onClick={() => run(() => api.assign(task.id, task.assignee === name ? null : name))}
            >
              {task.assignee === name && <Check />}
              {name}
            </button>
          ))}
        </div>
      </fieldset>
      <div className="stack-10">
        <button className="primary green" disabled={busy} onClick={() => run(() => api.complete(task.id), `Room ${room.number} is ready`, true)}>
          <Check size={22} /> Mark cleaned
        </button>
        <span className="muted center small">The room moves to Ready.</span>
      </div>
    </>
  )
}

function Occupied({ room, cleaners, busy, run }: { room: Room; cleaners: string[]; busy: boolean; run: Run }) {
  const [confirming, setConfirming] = useState(false)

  useEffect(() => {
    if (!confirming) return
    const timer = setTimeout(() => setConfirming(false), 4000)
    return () => clearTimeout(timer)
  }, [confirming])

  const open = requests(room)
  return (
    <>
      {notes(room).map((note) => (
        <div key={note.id} className="note">
          <span className="hanger" aria-hidden="true"><span /></span>
          <div className="stack-4">
            <strong className="text-17">{note.title}</strong>
            <span className="muted small">Note from the guest at {when(note.created_at)}. Clears when they check out.</span>
          </div>
        </div>
      ))}

      <div className="divided stack-12">
        <h3 className="label">Open requests</h3>
        {open.length === 0 && <p className="muted">Nothing asked for.</p>}
        {open.map((task) => <RequestCard key={task.id} task={task} cleaners={cleaners} busy={busy} run={run} />)}
      </div>

      <div className="stack-10">
        <button
          className="primary"
          disabled={busy}
          onClick={() => confirming
            ? run(() => api.checkOut(room.number), `Room ${room.number} checked out`, true)
            : setConfirming(true)}
        >
          {confirming ? 'Tap again to check out' : 'Check out guest'}
        </button>
        <span className="muted center small">The room moves to Dirty and a cleaning task is added.</span>
        <a className="muted center small underline" href={`/guest/${room.number}`} target="_blank" rel="noreferrer">
          Open this room's guest page
        </a>
      </div>
    </>
  )
}

function RequestCard({ task, cleaners, busy, run }: { task: Task; cleaners: string[]; busy: boolean; run: Run }) {
  const who = task.source === 'staff' ? 'Added by staff' : 'From the guest'
  return (
    <div className="card stack-12">
      <div className="stack-4">
        <strong className="text-17">{task.title}</strong>
        <span className="muted small">{who} at {when(task.created_at)}.</span>
      </div>
      {task.guest_text && (
        <details className="small">
          <summary>What the guest wrote</summary>
          <p className="quote">{task.guest_text}</p>
        </details>
      )}
      <div className="two-up">
        <label className="select-wrap">
          <span className="visually-hidden">Who is doing this?</span>
          <select
            value={task.assignee ?? ''}
            disabled={busy}
            onChange={(e) => run(() => api.assign(task.id, e.target.value || null))}
          >
            <option value="">Not assigned</option>
            {cleaners.map((name) => <option key={name} value={name}>{name}</option>)}
          </select>
        </label>
        <button className="secondary" disabled={busy} onClick={() => run(() => api.complete(task.id), 'Request done')}>
          Mark done
        </button>
      </div>
    </div>
  )
}

function Ready({ room, busy, run }: { room: Room; busy: boolean; run: Run }) {
  return (
    <>
      <div className="divided stack-4">
        <strong className="text-17">{room.cleaned_by ? `Cleaned by ${room.cleaned_by}` : 'Clean'}</strong>
        <span className="muted">Ready since {when(room.status_changed_at)}.</span>
      </div>
      <div className="stack-10">
        <button className="primary" disabled={busy} onClick={() => run(() => api.checkIn(room.number), `Room ${room.number} checked in`, true)}>
          Check in guest
        </button>
        <span className="muted center small">The room moves to Occupied.</span>
      </div>
    </>
  )
}
