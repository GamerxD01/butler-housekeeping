import { useCallback, useEffect, useState } from 'react'
import { api, ApiError, type Cleaner, type Overview, type RoomFilters } from './api'
import AttentionList from './AttentionList'
import FloorGrid from './FloorGrid'
import StaffPage from './StaffPage'
import { parseSearch, today } from './format'
import ReviewPage from './ReviewPage'
import RoomList from './RoomList'
import RoomSheet from './RoomSheet'

type Tab = 'board' | 'attention' | 'review' | 'staff'
const REFRESH_MS = 15_000

/** The manager's screen for a large hotel: the big picture first, then lists filtered on the server. */
export default function Manager({ onSwitch }: { onSwitch: () => void }) {
  const [overview, setOverview] = useState<Overview | null>(null)
  const [cleaners, setCleaners] = useState<Cleaner[]>([])
  const [error, setError] = useState<string | null>(null)
  const [tab, setTab] = useState<Tab>('board')
  const [search, setSearch] = useState('')
  const [filters, setFilters] = useState<RoomFilters>({})
  const [attentionReason, setAttentionReason] = useState('')
  const [highlight, setHighlight] = useState<string | null>(null)
  const [sheet, setSheet] = useState<{ number: string; priority?: boolean } | null>(null)
  const [version, setVersion] = useState(0) // bumped after every change, so open lists reload
  const [toast, setToast] = useState<string | null>(null)

  const load = useCallback(async () => {
    try {
      const [next, team] = await Promise.all([api.overview(), api.cleaners()])
      setOverview(next)
      setCleaners(team)
      setError(null)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Something went wrong. Try again.')
    }
  }, [])

  useEffect(() => {
    load()
    const timer = setInterval(() => { load(); setVersion((v) => v + 1) }, REFRESH_MS)
    return () => clearInterval(timer)
  }, [load])

  useEffect(() => {
    if (!toast) return
    const timer = setTimeout(() => setToast(null), 3500)
    return () => clearTimeout(timer)
  }, [toast])

  const changed = (message?: string) => {
    if (message) setToast(message)
    load()
    setVersion((v) => v + 1)
  }

  function runSearch(e: React.FormEvent) {
    e.preventDefault()
    const found = parseSearch(search)
    if (found.room) {
      setHighlight(found.room)
      setTab('board')
      setSheet({ number: found.room })
    } else {
      setHighlight(null)
      setFilters((f) => ({ ...f, floor: found.floor, q: found.q }))
    }
  }

  function clearSearch() {
    setSearch('')
    setHighlight(null)
    setFilters((f) => ({ ...f, floor: undefined, q: undefined }))
  }

  /** The summary counts double as shortcuts to the matching list. */
  function show(target: Partial<RoomFilters> | { attention: string }) {
    if ('attention' in target && typeof target.attention === 'string') {
      setAttentionReason(target.attention)
      setTab('attention')
    } else {
      setFilters({ floor: filters.floor, q: filters.q, ...(target as RoomFilters) })
      setTab('board')
    }
  }

  async function resetDemo() {
    await api.resetDemo().catch(() => null)
    changed('Demo data reset')
  }

  /** Tapping a count shows only those rooms in the floor grid; tapping it again shows them all. */
  const [only, setOnly] = useState<string | undefined>()
  function pick(group: string, target: Partial<RoomFilters> | { attention: string }) {
    const off = only === group
    setOnly(off ? undefined : group)
    if ('attention' in target) { setTab('board'); return }
    show(off ? {} : target)
  }

  const s = overview?.summary
  return (
    <div className="page">
      <header className="manager-header">
        <div className="stack-4">
          <h1>Housekeeping</h1>
          <span className="muted small">{today()}</span>
        </div>
        <form className="search" role="search" onSubmit={runSearch}>
          <label className="visually-hidden" htmlFor="search">Find a room, floor or guest</label>
          <input
            id="search"
            className="input"
            type="search"
            inputMode="search"
            placeholder="Room 103, floor 3xx or guest"
            value={search}
            onChange={(e) => (e.target.value ? setSearch(e.target.value) : clearSearch())}
          />
          <button className="primary">Find</button>
        </form>
        <div className="header-links">
          <button className="link" onClick={resetDemo}>Reset demo</button>
          <button className="link" onClick={onSwitch}>Switch</button>
        </div>
      </header>

      {error && !overview && (
        <div className="panel error-panel" role="alert">
          <strong>Couldn't load the hotel</strong>
          <p className="muted">{error}</p>
          <button className="primary" onClick={load}>Try again</button>
        </div>
      )}
      {error && overview && (
        <div className="inline-error" role="alert">{error} <button className="link" onClick={load}>Try again</button></div>
      )}

      <nav className="summary" aria-label="Summary">
        <Count label="Dirty" value={s?.dirty} tone="dirty" onClick={() => pick('dirty', { status: 'dirty' })} />
        <Count label="Ready" value={s?.ready} tone="ready" onClick={() => pick('ready', { status: 'ready' })} />
        <Count label="Occupied" value={s?.occupied} tone="occupied" onClick={() => pick('occupied', { status: 'occupied' })} />
        <Count label="Nobody on it" value={s?.unassigned} onClick={() => show({ unassigned: true })} />
        <Count label="Priority" value={s?.priority} onClick={() => pick('priority', { priority: true })} />
        <Count label="Overdue" value={s?.overdue} tone={s?.overdue ? 'late' : undefined} onClick={() => pick('overdue', { attention: 'overdue' })} />
        <Count label="Needs attention" value={s?.attention} onClick={() => pick('attention', { attention: '' })} />
      </nav>

      <nav className="tabs-line" aria-label="Views">
        <button aria-pressed={tab === 'board'} onClick={() => setTab('board')}>Board</button>
        <button aria-pressed={tab === 'attention'} onClick={() => setTab('attention')}>
          Needs attention {s ? <span className="badge">{s.attention}</span> : null}
        </button>
        <button aria-pressed={tab === 'review'} onClick={() => setTab('review')}>
          Requests to check {s?.to_check ? <span className="badge">{s.to_check}</span> : null}
        </button>
        <button aria-pressed={tab === 'staff'} onClick={() => setTab('staff')}>Staff</button>
      </nav>

      {tab === 'board' && (
        <>
          <FloorGrid
            only={only}
            onOnly={setOnly}
            overview={overview}
            floor={filters.floor}
            highlight={highlight}
            onOpen={(number) => setSheet({ number })}
          />
          <RoomList
            filters={filters}
            setFilters={setFilters}
            summary={s}
            cleaners={cleaners}
            version={version}
            onOpen={(number) => setSheet({ number })}
          />
        </>
      )}
      {tab === 'attention' && (
        <AttentionList
          floor={filters.floor}
          reason={attentionReason}
          setReason={setAttentionReason}
          cleaners={cleaners}
          version={version}
          onOpen={(number, priority) => setSheet({ number, priority })}
          onChanged={changed}
        />
      )}
      {tab === 'review' && (
        <div className="stack-16">
          <ReviewPage onChanged={changed} />
          <h2 className="section-label">Rooms that asked for something</h2>
          <AttentionList reason="open_request" setReason={() => {}} cleaners={cleaners} version={version}
            onOpen={(number, priority) => setSheet({ number, priority })} onChanged={changed} />
        </div>
      )}

      {tab === 'staff' && <StaffPage version={version} onChanged={changed} />}

      {sheet && (
        <RoomSheet
          key={sheet.number}
          number={sheet.number}
          editPriority={sheet.priority}
          cleaners={cleaners}
          onClose={() => setSheet(null)}
          onChanged={changed}
        />
      )}
      {toast && <div className="toast" role="status">{toast}</div>}
    </div>
  )
}

function Count({ label, value, tone, onClick }: { label: string; value?: number; tone?: string; onClick: () => void }) {
  return (
    <button className={`count-chip ${tone ?? ''}`} onClick={onClick}>
      <span className="count-value">{value ?? '–'}</span>
      <span className="count-label">{label}</span>
    </button>
  )
}
