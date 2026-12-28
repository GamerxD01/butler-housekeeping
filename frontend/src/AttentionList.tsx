import { useEffect, useState } from 'react'
import { api, ApiError, type Cleaner, type Room } from './api'
import { assignees, countdown, freeTask, groupAttention, matchesSearch, REASONS, requests } from './format'

type Props = {
  floor?: number
  reason: string
  setReason: (reason: string) => void
  cleaners: Cleaner[]
  version: number
  onOpen: (number: string, editPriority?: boolean) => void
  onChanged: (message?: string) => void
}

/** The manager's to-do list for the whole hotel: every room that needs action, in sections, most urgent section first. */
export default function AttentionList({ floor, reason, setReason, cleaners, version, onOpen, onChanged }: Props) {
  const [rooms, setRooms] = useState<Room[] | null>(null)
  const [cleaner, setCleaner] = useState('')
  const [search, setSearch] = useState('')
  const [floorFilter, setFloorFilter] = useState<number | undefined>(floor)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)

  useEffect(() => setFloorFilter(floor), [floor])

  useEffect(() => {
    let current = true
    api.attention({ floor: floorFilter, reason: reason || undefined })
      .then((list) => { if (current) { setRooms(list); setError(null) } })
      .catch((e) => current && setError(e instanceof ApiError ? e.message : 'Something went wrong.'))
    return () => { current = false }
  }, [floorFilter, reason, version])

  async function assign(room: Room, taskId: number, name: string) {
    setBusy(room.number)
    try {
      await api.assign(taskId, name)
      onChanged(`Room ${room.number} assigned to ${name}`)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Something went wrong.')
    } finally {
      setBusy(null)
    }
  }

  const shown = rooms?.filter((r) => (!cleaner || assignees(r).includes(cleaner)) && matchesSearch(r, search)) ?? null

  return (
    <section className="stack-10" aria-label="Needs attention">
      <input className="input attention-search" type="search" value={search} onChange={(e) => setSearch(e.target.value)}
        placeholder="Room 908, floor 3xx, guest or cleaner" aria-label="Search needs attention" />
      <div className="filter-row">
        <select aria-label="Floor" value={floorFilter ?? ''} onChange={(e) => setFloorFilter(e.target.value ? Number(e.target.value) : undefined)}>
          <option value="">All floors</option>
          {Array.from({ length: 10 }, (_, i) => i + 1).map((f) => <option key={f} value={f}>Floor {f}</option>)}
        </select>
        <select aria-label="Reason" value={reason} onChange={(e) => setReason(e.target.value)}>
          <option value="">All reasons</option>
          {Object.entries(REASONS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select>
        <select aria-label="Cleaner" value={cleaner} onChange={(e) => setCleaner(e.target.value)}>
          <option value="">All cleaners</option>
          {cleaners.map((c) => <option key={c.name} value={c.name}>{c.name}</option>)}
        </select>
      </div>

      {error && <p className="inline-error" role="alert">{error}</p>}
      {!shown ? (
        <ul className="room-list" aria-busy="true" aria-label="Loading">
          {[0, 1, 2].map((i) => <li key={i} className="skeleton-row"><span /><span /></li>)}
        </ul>
      ) : shown.length === 0 ? (
        <div className="panel empty">
          <span className="muted">{search ? `Nothing matches "${search}"` : 'Nothing needs attention'}</span>
          {search && <button className="secondary small-button" onClick={() => setSearch('')}>Clear search</button>}
        </div>
      ) : (
        groupAttention(shown).map((section) => (
          <section key={section.key} className="attention-section" aria-label={section.label}>
            <h3 className="section-label">{section.label} <span className="muted">{section.rooms.length}</span></h3>
            <ul className="attention-list">
              {section.rooms.map((room) => (
                <Row key={room.number} room={room} busy={busy === room.number}
                  onAssign={(taskId, name) => assign(room, taskId, name)} onOpen={onOpen} />
              ))}
            </ul>
          </section>
        ))
      )}
    </section>
  )
}

type RowProps = {
  room: Room
  busy: boolean
  onAssign: (taskId: number, name: string) => void
  onOpen: (number: string, editPriority?: boolean) => void
}

function Row({ room, busy, onAssign, onOpen }: RowProps) {
  const due = room.deadline ? countdown(room.deadline) : null
  const free = freeTask(room)
  const people = assignees(room)
  const held = room.open_tasks.find((t) => t.kind !== 'note' && t.assignee)
  const asked = requests(room).map((t) => t.title)
  return (
    <li className="attention-row">
      <button className="attention-main" onClick={() => onOpen(room.number)}>
        <span className="room-number">{room.number}</span>
        <span className="stack-6">
          <span className="row-wrap">
            {room.reasons.map((r) => <span key={r} className={`why ${r}`}>{REASONS[r] ?? r}</span>)}
          </span>
          {asked.length > 0 && <span className="asked">{asked.join(', ')}</span>}
          <span className="muted small">
            Floor {room.floor}, {people.length ? people.join(', ') : 'nobody on it'}
            {room.priority_reason ? `, ${room.priority_reason}` : ''}
          </span>
          {due && <span className={due.late ? 'due late' : 'due'}>{due.text}</span>}
        </span>
      </button>
      <div className="attention-actions">
        {free && room.suggested_cleaner && (
          <button className="primary small-button" disabled={busy} onClick={() => onAssign(free.id, room.suggested_cleaner!)}>
            Assign {room.suggested_cleaner}
          </button>
        )}
        {!free && held && room.reasons.includes('escalated') && room.suggested_cleaner && (
          <button className="primary small-button" disabled={busy} onClick={() => onAssign(held.id, room.suggested_cleaner!)}>
            Move to {room.suggested_cleaner}
          </button>
        )}
        {room.priority === 'normal' && room.status === 'dirty' && (
          <button className="secondary small-button" onClick={() => onOpen(room.number, true)}>Priority</button>
        )}
        <button className="secondary small-button" onClick={() => onOpen(room.number)}>Open</button>
      </div>
    </li>
  )
}
