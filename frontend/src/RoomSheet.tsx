import { useEffect, useRef, useState } from 'react'
import { api, ApiError, type Room, type Task } from './api'
import { cleaningTask, notes, onDay, roomCount, requests, when } from './format'
import { Check, Close } from './icons'

type Props = {
  room: Room
  cleaners: string[]
  load: Record<string, number> // rooms each cleaner already has
  onClose: () => void
  onChanged: (message?: string) => void
}

const STATUS_LABEL = { occupied: 'Occupied', dirty: 'Dirty', ready: 'Ready' }

/** Details and actions for one room, shown as a sheet from the bottom of the screen. */
export default function RoomSheet({ room, cleaners, load, onClose, onChanged }: Props) {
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

        {room.status === 'dirty' && <Dirty room={room} cleaners={cleaners} load={load} busy={busy} run={run} />}
        {room.status === 'occupied' && <Occupied room={room} cleaners={cleaners} load={load} busy={busy} run={run} />}
        {room.status === 'ready' && <Ready room={room} busy={busy} run={run} />}

        {error && <p className="form-error" role="alert">{error}</p>}
      </div>
    </dialog>
  )
}

type Run = (action: () => Promise<unknown>, message?: string, close?: boolean) => Promise<void>

type People = { cleaners: string[]; load: Record<string, number> }

function Dirty({ room, cleaners, load, busy, run }: People & { room: Room; busy: boolean; run: Run }) {
  const task = cleaningTask(room)
  if (!task) return <p className="muted">No cleaning task</p>
  return (
    <>
      <div className="divided stack-4">
        <strong className="text-17">{task.title}</strong>
        <span className="muted">Checked out {when(task.created_at)}</span>
      </div>
      <fieldset className="stack-10" disabled={busy}>
        <legend className="label">Assign a cleaner</legend>
        <div className="choice-grid">
          {cleaners.map((name) => (
            <button
              key={name}
              className="choice"
              aria-pressed={task.assignee === name}
              onClick={() => run(() => api.assign(task.id, task.assignee === name ? null : name))}
            >
              <span className="choice-name">{task.assignee === name && <Check />}{name}</span>
              <span className="choice-load">{roomCount(load[name])}</span>
            </button>
          ))}
        </div>
      </fieldset>
      <div className="stack-10">
        <button className="primary green" disabled={busy} onClick={() => run(() => api.complete(task.id), `Room ${room.number} is ready`, true)}>
          <Check size={22} /> Mark cleaned
        </button>
      </div>
    </>
  )
}

function Occupied({ room, cleaners, load, busy, run }: People & { room: Room; busy: boolean; run: Run }) {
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
            <span className="muted small">Guest note, {when(note.created_at)}</span>
          </div>
        </div>
      ))}

      <div className="divided stack-12">
        <h3 className="label">Open requests</h3>
        {open.length === 0 && <p className="muted">None</p>}
        {open.map((task) => <RequestCard key={task.id} task={task} cleaners={cleaners} load={load} busy={busy} run={run} />)}
      </div>

      <div className="stack-10">
        <button
          className="primary"
          disabled={busy}
          onClick={() => confirming
            ? run(() => api.checkOut(room.number), `Room ${room.number} checked out`, true)
            : setConfirming(true)}
        >
          {confirming ? 'Tap again to confirm' : 'Check out guest'}
        </button>
        <a className="muted center small underline" href={`/guest/${room.number}`} target="_blank" rel="noreferrer">
          Guest page
        </a>
      </div>
    </>
  )
}

function RequestCard({ task, cleaners, load, busy, run }: People & { task: Task; busy: boolean; run: Run }) {
  return (
    <div className="card stack-12">
      <div className="stack-4">
        <strong className="text-17">{task.title}</strong>
        <span className="muted small">{when(task.created_at)}</span>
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
            {cleaners.map((name) => <option key={name} value={name}>{name}, {roomCount(load[name])}</option>)}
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
        <span className="muted">Ready since {when(room.status_changed_at)}</span>
      </div>
      <div className="stack-10">
        <button className="primary" disabled={busy} onClick={() => run(() => api.checkIn(room.number), `Room ${room.number} checked in`, true)}>
          Check in guest
        </button>
      </div>
    </>
  )
}
