import { useCallback, useEffect, useRef, useState } from 'react'
import { api, ApiError, type Activity, type Cleaner, type Priority, type Room, type Task } from './api'
import { cleaningTask, countdown, historyLine, hotelClock, jobCount, notes, onDay, REASONS, requests, when } from './format'
import { Check, Close } from './icons'

type Props = {
  number: string
  editPriority?: boolean // open with the priority form showing
  cleaners: Cleaner[]
  onClose: () => void
  onChanged: (message?: string) => void
}

const STATUS_LABEL = { occupied: 'Occupied', dirty: 'Dirty', ready: 'Ready' }

/** Details and actions for one room, shown as a sheet from the bottom of the screen. */
export default function RoomSheet({ number, editPriority, cleaners: everyone, onClose, onChanged }: Props) {
  const cleaners = everyone.filter((c) => c.on_duty !== false) // nobody who has gone home for the day
  const dialog = useRef<HTMLDialogElement>(null)
  const [room, setRoom] = useState<Room | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(() => {
    api.room(number).then(setRoom).catch((e) => setError(e instanceof ApiError ? e.message : 'Something went wrong.'))
  }, [number])

  useEffect(() => {
    dialog.current?.showModal()
    load()
  }, [load])

  /** Runs an API call, shows any error inside the sheet, and refreshes the sheet and the board. */
  async function run(action: () => Promise<unknown>, message?: string, close = false) {
    setBusy(true)
    setError(null)
    try {
      await action()
      onChanged(message)
      if (close) onClose()
      else load()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Something went wrong. Try again.')
    } finally {
      setBusy(false)
    }
  }

  const due = room?.deadline ? countdown(room.deadline) : null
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
            <h2 id="sheet-title" className="sheet-number">{number}</h2>
            {room && (
              <div className="row-wrap">
                <span className={`pill ${room.status}`}>{STATUS_LABEL[room.status]}</span>
                {room.priority !== 'normal' && <span className="pill urgent">{room.priority === 'urgent' ? 'Urgent' : 'High priority'}</span>}
                {room.arriving_today && room.status !== 'occupied' && <span className="pill occupied">Guest arriving today</span>}
                {room.status === 'occupied' && (
                  <span className="muted">
                    {[room.guest_name, room.departs_on && `leaves ${onDay(room.departs_on)}`].filter(Boolean).join(', ')}
                  </span>
                )}
              </div>
            )}
            {due && <span className={due.late ? 'due late' : 'due'}>{due.text}</span>}
            {room && room.reasons.some((r) => r !== 'priority') && (
              <div className="row-wrap">
                {room.reasons.filter((r) => r !== 'priority').map((r) => <span key={r} className={`why ${r}`}>{REASONS[r] ?? r}</span>)}
              </div>
            )}
          </div>
          <button className="icon-button" aria-label="Close" onClick={onClose}><Close /></button>
        </div>

        {!room && !error && <p className="muted" aria-busy="true">Loading…</p>}
        {room?.status === 'dirty' && <Dirty room={room} cleaners={cleaners} busy={busy} run={run} />}
        {room?.status === 'occupied' && <Occupied room={room} cleaners={cleaners} busy={busy} run={run} />}
        {room?.status === 'ready' && <Ready room={room} busy={busy} run={run} />}
        {room && room.status !== 'ready' && <PrioritySection room={room} startOpen={!!editPriority} busy={busy} run={run} />}
        {room && <History number={number} changed={room.status_changed_at + room.open_tasks.map((t) => t.assignee).join()} />}

        {error && <p className="form-error" role="alert">{error}</p>}
      </div>
    </dialog>
  )
}

type Run = (action: () => Promise<unknown>, message?: string, close?: boolean) => Promise<void>

function cleanerLabel(c: Cleaner) {
  return `${c.floor ? `Floor ${c.floor}` : 'Any floor'}, ${jobCount(c.open_jobs)}`
}

function Dirty({ room, cleaners, busy, run }: { room: Room; cleaners: Cleaner[]; busy: boolean; run: Run }) {
  const [choosing, setChoosing] = useState(false)
  const task = cleaningTask(room)
  if (!task) return <p className="muted">No cleaning task</p>
  const cleaned = (by?: string) =>
    run(() => api.complete(task.id, { by, actor: 'Manager' }), `Room ${room.number} is ready`, true)
  return (
    <>
      <div className="divided stack-4">
        <strong className="text-17">{task.title}</strong>
        <span className="muted">Checked out {when(task.created_at)}</span>
      </div>
      <fieldset className="stack-10" disabled={busy}>
        <legend className="label">Assign a cleaner</legend>
        <div className="choice-grid">
          {cleaners.map((c) => (
            <button
              key={c.name}
              className={c.name === room.suggested_cleaner ? 'choice suggested' : 'choice'}
              aria-pressed={task.assignee === c.name}
              onClick={() => run(() => api.assign(task.id, task.assignee === c.name ? null : c.name))}
            >
              <span className="choice-name">{task.assignee === c.name && <Check />}{c.name}</span>
              <span className="choice-load">{c.name === room.suggested_cleaner ? `Suggested, ${jobCount(c.open_jobs)}` : cleanerLabel(c)}</span>
            </button>
          ))}
        </div>
      </fieldset>
      {choosing ? (
        <fieldset className="stack-10" disabled={busy}>
          <legend className="label">Who cleaned it?</legend>
          <div className="choice-grid">
            {cleaners.map((c) => (
              <button key={c.name} className="choice" onClick={() => cleaned(c.name)}>
                <span className="choice-name">{c.name}</span>
                <span className="choice-load">{cleanerLabel(c)}</span>
              </button>
            ))}
          </div>
          <button className="secondary" onClick={() => setChoosing(false)}>Cancel</button>
        </fieldset>
      ) : (
        <button className="primary green" disabled={busy} onClick={() => (task.assignee ? cleaned() : setChoosing(true))}>
          <Check size={22} /> Mark cleaned
        </button>
      )}
    </>
  )
}

function Occupied({ room, cleaners, busy, run }: { room: Room; cleaners: Cleaner[]; busy: boolean; run: Run }) {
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
          {confirming ? 'Tap again to confirm' : 'Check out guest'}
        </button>
        <a className="muted center small underline" href={`/guest/${room.number}`} target="_blank" rel="noreferrer">
          Guest page
        </a>
      </div>
    </>
  )
}

function RequestCard({ task, cleaners, busy, run }: { task: Task; cleaners: Cleaner[]; busy: boolean; run: Run }) {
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
          <select value={task.assignee ?? ''} disabled={busy} onChange={(e) => run(() => api.assign(task.id, e.target.value || null))}>
            <option value="">Not assigned</option>
            {cleaners.map((c) => <option key={c.name} value={c.name}>{c.name}, {cleanerLabel(c)}</option>)}
          </select>
        </label>
        <button className="secondary" disabled={busy} onClick={() => run(() => api.complete(task.id, { actor: 'Manager' }), 'Request done')}>
          Mark done
        </button>
      </div>
    </div>
  )
}

const SEND_BACK = ['Bathroom', 'Bed', 'Floor', 'Smell']

function Ready({ room, busy, run }: { room: Room; busy: boolean; run: Run }) {
  const [sending, setSending] = useState(false)
  const [reason, setReason] = useState('')
  return (
    <>
      <div className="divided stack-4">
        <strong className="text-17">{room.cleaned_by ? `Cleaned by ${room.cleaned_by}` : 'Clean'}</strong>
        <span className="muted">Ready since {when(room.status_changed_at)}</span>
      </div>
      <button className="primary" disabled={busy} onClick={() => run(() => api.checkIn(room.number), `Room ${room.number} checked in`, true)}>
        Check in guest
      </button>
      {sending ? (
        <form
          className="divided stack-12"
          onSubmit={(e) => {
            e.preventDefault()
            run(() => api.sendBack(room.number, reason),
              `Room ${room.number} sent back${room.cleaned_by ? ` to ${room.cleaned_by}` : ''}`, true)
          }}
        >
          <h3 className="label">Send back to cleaning</h3>
          <label className="stack-6">
            <span className="label">What needs another look?</span>
            <input className="input" maxLength={80} value={reason} placeholder="Bathroom" onChange={(e) => setReason(e.target.value)} />
          </label>
          <div className="row-wrap">
            {SEND_BACK.map((p) => (
              <button key={p} type="button" className="toggle" aria-pressed={reason === p} onClick={() => setReason(p)}>{p}</button>
            ))}
          </div>
          <div className="two-up">
            <button className="primary" disabled={busy}>Send back</button>
            <button type="button" className="secondary" disabled={busy} onClick={() => setSending(false)}>Cancel</button>
          </div>
        </form>
      ) : (
        <button className="secondary" disabled={busy} onClick={() => setSending(true)}>Send back to cleaning</button>
      )}
    </>
  )
}

/** Who did what to this room, newest first. Loaded when opened, and again after each change. */
function History({ number, changed }: { number: string; changed: string }) {
  const [open, setOpen] = useState(false)
  const [lines, setLines] = useState<Activity[] | null>(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    if (!open) return
    api.history(number).then((h) => { setLines(h); setFailed(false) }).catch(() => setFailed(true))
  }, [open, number, changed])

  return (
    <details className="divided history" onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}>
      <summary>History</summary>
      {failed && <p className="muted small">Couldn't load the history.</p>}
      {!failed && open && !lines && <p className="muted small" aria-busy="true">Loading…</p>}
      {lines && lines.length === 0 && <p className="muted small">Nothing recorded yet</p>}
      {lines && lines.length > 0 && (
        <ol className="history-list">
          {lines.map((a, i) => (
            <li key={i}><span className="muted">{when(a.at)}</span> {historyLine(a)}</li>
          ))}
        </ol>
      )}
    </details>
  )
}

const PRESETS = ['Paid early check-in', 'VIP guest', 'Guest complaint']

/** Mark a room high or urgent, with a ready-by time today and a reason. Its job then tops the cleaner's queue. */
function PrioritySection({ room, startOpen, busy, run }: { room: Room; startOpen: boolean; busy: boolean; run: Run }) {
  const [editing, setEditing] = useState(startOpen)
  const [level, setLevel] = useState<Priority>(room.priority === 'normal' ? 'urgent' : room.priority)
  const [readyBy, setReadyBy] = useState(room.ready_by ? hotelClock(new Date(room.ready_by)) : defaultReadyBy())
  const [reason, setReason] = useState(room.priority_reason ?? '')

  if (!editing) {
    return (
      <div className="divided priority-box">
        {room.priority === 'normal' ? (
          <button className="secondary" disabled={busy} onClick={() => setEditing(true)}>Mark as priority</button>
        ) : (
          <div className="two-up">
            <button className="secondary" disabled={busy} onClick={() => setEditing(true)}>Change priority</button>
            <button className="secondary" disabled={busy}
              onClick={() => run(() => api.clearPriority(room.number), `Room ${room.number} is back to normal`)}>
              Clear priority
            </button>
          </div>
        )}
      </div>
    )
  }

  return (
    <form
      className="divided stack-12"
      onSubmit={(e) => {
        e.preventDefault()
        run(() => api.setPriority(room.number, level, readyBy, reason), `Room ${room.number} marked ${level}`)
          .then(() => setEditing(false))
      }}
    >
      <h3 className="label">Priority</h3>
      <div className="segmented" role="group" aria-label="Level">
        <button type="button" aria-pressed={level === 'high'} onClick={() => setLevel('high')}>High</button>
        <button type="button" aria-pressed={level === 'urgent'} onClick={() => setLevel('urgent')}>Urgent</button>
      </div>
      <label className="stack-6">
        <span className="label">Ready by (today, hotel time)</span>
        <input className="input" type="time" value={readyBy} onChange={(e) => setReadyBy(e.target.value)} />
      </label>
      <label className="stack-6">
        <span className="label">Reason</span>
        <input className="input" maxLength={80} value={reason} placeholder="Paid early check-in" onChange={(e) => setReason(e.target.value)} />
      </label>
      <div className="row-wrap">
        {PRESETS.map((p) => (
          <button key={p} type="button" className="toggle" aria-pressed={reason === p} onClick={() => setReason(p)}>{p}</button>
        ))}
      </div>
      <div className="two-up">
        <button className="primary" disabled={busy}>Save priority</button>
        <button type="button" className="secondary" disabled={busy} onClick={() => setEditing(false)}>Cancel</button>
      </div>
    </form>
  )
}

/** 12:00 if that is still at least 30 minutes away at the hotel, otherwise two hours from now. */
function defaultReadyBy(): string {
  const now = Date.now()
  const noon = hotelClock(new Date(now + 30 * 60e3)) < '12:00'
  return noon ? '12:00' : hotelClock(new Date(Math.ceil((now + 2 * 3600e3) / 900e3) * 900e3))
}
