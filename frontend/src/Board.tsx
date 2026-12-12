import { useCallback, useEffect, useState } from 'react'
import { api, ApiError, type Room, type RoomStatus } from './api'
import { summary, today } from './format'
import { Chevron } from './icons'
import ReviewPage from './ReviewPage'
import RoomSheet from './RoomSheet'

const COLUMNS: { status: RoomStatus; label: string; hint: string; emptyTitle: string; emptyText: string }[] = [
  {
    status: 'dirty', label: 'Dirty', hint: 'Rooms to clean. Guests arriving today come first.',
    emptyTitle: 'Every room is clean', emptyText: 'When a guest checks out, the room shows up here.',
  },
  {
    status: 'occupied', label: 'Occupied', hint: 'Guests are in these rooms.',
    emptyTitle: 'No guests in', emptyText: 'Rooms show up here when a guest checks in.',
  },
  {
    status: 'ready', label: 'Ready', hint: 'Clean and ready for the next guest.',
    emptyTitle: 'No rooms ready yet', emptyText: 'Rooms show up here once they are cleaned.',
  },
]

const REFRESH_MS = 15_000

export default function Board() {
  const [rooms, setRooms] = useState<Room[] | null>(null)
  const [reviewCount, setReviewCount] = useState(0)
  const [cleaners, setCleaners] = useState<string[]>([])
  const [error, setError] = useState<string | null>(null)
  const [tab, setTab] = useState<RoomStatus>('dirty')
  const [openRoom, setOpenRoom] = useState<string | null>(null)
  const [reviewing, setReviewing] = useState(false)
  const [toast, setToast] = useState<string | null>(null)

  const load = useCallback(async () => {
    try {
      const [roomList, toReview] = await Promise.all([api.rooms(), api.requestsToReview()])
      setRooms(roomList)
      setReviewCount(toReview.length)
      setError(null)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Something went wrong. Try again.')
    }
  }, [])

  useEffect(() => {
    load()
    api.cleaners().then(setCleaners).catch(() => setCleaners([]))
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

  const changed = (message?: string) => {
    if (message) setToast(message)
    load()
  }

  if (reviewing) {
    return (
      <>
        <ReviewPage onBack={() => { setReviewing(false); load() }} onChanged={changed} />
        {toast && <div className="toast" role="status">{toast}</div>}
      </>
    )
  }

  const selected = rooms?.find((r) => r.number === openRoom) ?? null

  return (
    <div className="page">
      <header className="board-header">
        <h1>Housekeeping</h1>
        <span className="muted">{today()}</span>
      </header>

      {reviewCount > 0 && (
        <button className="review-bar" onClick={() => setReviewing(true)}>
          <span className="count">{reviewCount}</span>
          <span className="grow">{reviewCount === 1 ? 'Guest request needs a look' : 'Guest requests need a look'}</span>
          <Chevron size={20} />
        </button>
      )}

      {error && rooms && (
        <div className="inline-error" role="alert">
          {error} <button className="link" onClick={load}>Try again</button>
        </div>
      )}

      {!rooms && error ? (
        <div className="panel error-panel" role="alert">
          <strong>Couldn't load rooms</strong>
          <p className="muted">{error}</p>
          <button className="primary" onClick={load}>Try again</button>
        </div>
      ) : (
        <>
          <nav className="tabs" aria-label="Room status">
            {COLUMNS.map((c) => (
              <button key={c.status} aria-pressed={tab === c.status} onClick={() => setTab(c.status)}>
                <span className={`dot ${c.status}`} />
                {c.label}
                {rooms && <span className="tab-count">{rooms.filter((r) => r.status === c.status).length}</span>}
              </button>
            ))}
          </nav>

          <div className="columns">
            {COLUMNS.map((c) => {
              const list = rooms?.filter((r) => r.status === c.status)
              return (
                <section key={c.status} className="column" data-active={tab === c.status} aria-label={c.label}>
                  <h2 className="column-title">
                    <span className={`dot ${c.status}`} />{c.label}
                    {list && <span className="tab-count">{list.length}</span>}
                  </h2>
                  <p className="hint">{c.hint}</p>
                  {!list ? (
                    <ul className="room-list" aria-busy="true" aria-label="Loading rooms">
                      {[0, 1, 2].map((i) => (
                        <li key={i} className="skeleton-row"><span /><span /></li>
                      ))}
                    </ul>
                  ) : list.length === 0 ? (
                    <div className="panel empty">
                      <strong>{c.emptyTitle}</strong>
                      <p className="muted">{c.emptyText}</p>
                    </div>
                  ) : (
                    <ul className="room-list">
                      {list.map((room) => {
                        const [line1, line2] = summary(room)
                        return (
                          <li key={room.number}>
                            <button className="room-row" onClick={() => { setToast(null); setOpenRoom(room.number) }}>
                              <span className="room-number">{room.number}</span>
                              <span className="room-lines">
                                <strong>{line1}</strong>
                                <span className="muted">{line2}</span>
                              </span>
                              {room.arriving_today && room.status !== 'occupied' && <span className="pill occupied">Arriving</span>}
                              <span className="chevron"><Chevron /></span>
                            </button>
                          </li>
                        )
                      })}
                    </ul>
                  )}
                </section>
              )
            })}
          </div>
        </>
      )}

      {selected && (
        <RoomSheet room={selected} cleaners={cleaners} onClose={() => setOpenRoom(null)} onChanged={changed} />
      )}
      {toast && <div className="toast" role="status">{toast}</div>}
    </div>
  )
}
