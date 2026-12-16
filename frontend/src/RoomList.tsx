import { useEffect, useState } from 'react'
import { api, ApiError, type Cleaner, type Room, type RoomFilters, type RoomStatus, type Summary } from './api'
import { countdown, summary as lines } from './format'
import { Chevron } from './icons'

type Props = {
  filters: RoomFilters
  setFilters: (f: RoomFilters) => void
  summary?: Summary
  cleaners: Cleaner[]
  version: number
  onOpen: (number: string) => void
}

const PAGE = 25
const STATUSES: { value?: RoomStatus; label: string }[] = [
  { label: 'All' }, { value: 'dirty', label: 'Dirty' }, { value: 'occupied', label: 'Occupied' }, { value: 'ready', label: 'Ready' },
]
const TOGGLES: { key: 'priority' | 'arriving' | 'unassigned' | 'attention'; label: string }[] = [
  { key: 'priority', label: 'Priority' },
  { key: 'arriving', label: 'Arriving today' },
  { key: 'unassigned', label: 'Nobody on it' },
  { key: 'attention', label: 'Needs attention' },
]

/** Rooms matching the filters, 25 at a time. The server does the filtering. */
export default function RoomList({ filters, setFilters, summary, cleaners, version, onOpen }: Props) {
  const [pages, setPages] = useState(1)
  const [result, setResult] = useState<{ rooms: Room[]; total: number } | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => setPages(1), [filters])

  useEffect(() => {
    let current = true
    api.rooms({ ...filters, limit: PAGE * pages })
      .then((page) => { if (current) { setResult(page); setError(null) } })
      .catch((e) => current && setError(e instanceof ApiError ? e.message : 'Something went wrong.'))
    return () => { current = false }
  }, [filters, pages, version])

  const set = (patch: Partial<RoomFilters>) => setFilters({ ...filters, ...patch })
  const countFor = (status?: RoomStatus) => (status && summary ? summary[status] : undefined)

  return (
    <section className="stack-10" aria-label="Rooms">
      <div className="list-tools">
        <div className="segmented" role="group" aria-label="Status">
          {STATUSES.map((s) => (
            <button key={s.label} aria-pressed={filters.status === s.value} onClick={() => set({ status: s.value })}>
              {s.label} {countFor(s.value) !== undefined && <span className="tab-count">{countFor(s.value)}</span>}
            </button>
          ))}
        </div>
        <div className="filter-row">
          <select aria-label="Floor" value={filters.floor ?? ''} onChange={(e) => set({ floor: e.target.value ? Number(e.target.value) : undefined })}>
            <option value="">All floors</option>
            {Array.from({ length: 10 }, (_, i) => i + 1).map((f) => <option key={f} value={f}>Floor {f}</option>)}
          </select>
          <select aria-label="Cleaner" value={filters.cleaner ?? ''} onChange={(e) => set({ cleaner: e.target.value || undefined })}>
            <option value="">All cleaners</option>
            {cleaners.map((c) => <option key={c.name} value={c.name}>{c.name}</option>)}
          </select>
          {TOGGLES.map((t) => (
            <button key={t.key} className="toggle" aria-pressed={!!filters[t.key]} onClick={() => set({ [t.key]: !filters[t.key] })}>
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {error && <p className="inline-error" role="alert">{error}</p>}
      {!result ? (
        <ul className="room-list" aria-busy="true" aria-label="Loading rooms">
          {[0, 1, 2].map((i) => <li key={i} className="skeleton-row"><span /><span /></li>)}
        </ul>
      ) : result.total === 0 ? (
        <div className="panel empty"><span className="muted">No rooms match</span></div>
      ) : (
        <>
          <ul className="room-list">
            {result.rooms.map((room) => {
              const [line1, line2] = lines(room)
              const due = room.deadline ? countdown(room.deadline) : null
              return (
                <li key={room.number}>
                  <button className="room-row" onClick={() => onOpen(room.number)}>
                    <span className="room-number">{room.number}</span>
                    <span className="room-lines">
                      <strong>{line1}</strong>
                      <span className="muted">{line2}</span>
                      <span className="row-wrap">
                        {room.priority !== 'normal' && <span className="pill urgent">{room.priority_reason || 'Priority'}</span>}
                        {room.arriving_today && room.status !== 'occupied' && <span className="pill occupied">Guest arriving today</span>}
                        {due && <span className={due.late ? 'due late' : 'due'}>{due.text}</span>}
                      </span>
                    </span>
                    <span className="chevron"><Chevron /></span>
                  </button>
                </li>
              )
            })}
          </ul>
          <div className="list-foot">
            <span className="muted small">Showing {result.rooms.length} of {result.total}</span>
            {result.rooms.length < result.total && (
              <button className="secondary" onClick={() => setPages((p) => p + 1)}>Show {Math.min(PAGE, result.total - result.rooms.length)} more</button>
            )}
          </div>
        </>
      )}
    </section>
  )
}
