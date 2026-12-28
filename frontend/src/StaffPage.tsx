import { useEffect, useState } from 'react'
import { api, ApiError, type StaffRow } from './api'

type Props = { version: number; onChanged: (message?: string) => void }

/** Today's work by cleaner, and who is on shift. Sending someone home puts their rooms back in the pool. */
export default function StaffPage({ version, onChanged }: Props) {
  const [rows, setRows] = useState<StaffRow[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [confirming, setConfirming] = useState<string | null>(null)

  useEffect(() => {
    api.staffToday().then((r) => { setRows(r); setError(null) })
      .catch((e) => setError(e instanceof ApiError ? e.message : 'Something went wrong. Try again.'))
  }, [version])

  useEffect(() => {
    if (!confirming) return
    const timer = setTimeout(() => setConfirming(null), 4000)
    return () => clearTimeout(timer)
  }, [confirming])

  async function toggle(row: StaffRow) {
    if (row.on_duty && confirming !== row.name) {
      setConfirming(row.name)
      return
    }
    setBusy(row.name)
    setConfirming(null)
    try {
      if (row.on_duty) {
        const { released } = await api.offShift(row.name)
        onChanged(`${row.name} is gone for the day${released ? `; ${released} ${released === 1 ? 'room' : 'rooms'} back in the pool` : ''}`)
      } else {
        await api.onShift(row.name)
        onChanged(`${row.name} is back on shift`)
      }
    } catch (e) {
      onChanged(e instanceof ApiError ? e.message : 'Something went wrong. Try again.')
    } finally {
      setBusy(null)
    }
  }

  if (error && !rows) return <div className="panel error-panel" role="alert"><strong>Couldn't load the staff list</strong><p className="muted">{error}</p></div>
  if (!rows) return <div className="panel" aria-busy="true"><span className="muted">Loading…</span></div>

  return (
    <section className="stack-10" aria-label="Staff today">
      <div className="table-wrap">
        <table className="staff-table">
          <thead>
            <tr>
              <th>Cleaner</th><th>Open jobs</th><th>Done today</th><th>Average time</th><th>Late</th><th />
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.name} className={row.on_duty ? '' : 'off-duty'}>
                <td>
                  <strong>{row.name}</strong>
                  <span className="muted small"> {row.floor ? `Floor ${row.floor}` : 'Any floor'}{row.on_duty ? '' : ', gone for the day'}</span>
                </td>
                <td>{row.open_jobs}</td>
                <td>{row.done}</td>
                <td>{row.avg_minutes === null ? <span className="muted">–</span> : `${row.avg_minutes} min`}</td>
                <td className={row.late ? 'late-count' : ''}>{row.late}</td>
                <td>
                  <button className="secondary small-button" disabled={busy === row.name} onClick={() => toggle(row)}>
                    {row.on_duty ? (confirming === row.name ? 'Tap again to confirm' : 'Gone for the day') : 'Back on shift'}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted small">Average time is from getting a room to finishing it. Late means finished after its ready-by time.</p>
    </section>
  )
}
