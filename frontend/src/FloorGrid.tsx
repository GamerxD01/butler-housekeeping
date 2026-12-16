import type { Overview, Tile } from './api'

type Props = {
  only?: string
  onOnly?: (group: string | undefined) => void
  overview: Overview | null
  floor?: number // the searched floor stays bright, the others fade
  highlight: string | null // a searched room gets a ring
  onOpen: (number: string) => void
}

const STATUS = { dirty: 'dirty', occupied: 'occupied', ready: 'ready' }

function label(tile: Tile): string {
  const marks = [tile.priority && 'priority', tile.overdue && 'overdue', tile.attention && 'needs attention']
  return [`Room ${tile.number}`, STATUS[tile.status], ...marks.filter(Boolean)].join(', ')
}

/** Every room at a glance: one row per floor, one square per room. Tap a square to open the room. */
/** Whether a tile is in the group picked from the summary counts (dirty, ready, occupied, priority, overdue, attention). */
function inGroup(tile: Tile, only?: string): boolean {
  if (!only) return true
  if (only === 'dirty' || only === 'ready' || only === 'occupied') return tile.status === only
  return Boolean(tile[only as 'priority' | 'overdue' | 'attention'])
}

export default function FloorGrid({ overview, floor, highlight, only, onOnly, onOpen }: Props) {
  if (!overview) {
    return <div className="grid-panel" aria-busy="true"><div className="grid-skeleton" /></div>
  }
  return (
    <section className="grid-panel" aria-label="Rooms by floor">
      <div className="grid-legend">
        <button aria-pressed={only === 'dirty'} onClick={() => onOnly?.(only === 'dirty' ? undefined : 'dirty')}><i className="tile dirty" /> Dirty</button>
        <button aria-pressed={only === 'occupied'} onClick={() => onOnly?.(only === 'occupied' ? undefined : 'occupied')}><i className="tile occupied" /> Occupied</button>
        <button aria-pressed={only === 'ready'} onClick={() => onOnly?.(only === 'ready' ? undefined : 'ready')}><i className="tile ready" /> Ready</button>
        <button aria-pressed={only === 'priority'} onClick={() => onOnly?.(only === 'priority' ? undefined : 'priority')}><i className="tile occupied priority" /> Priority</button>
        <button aria-pressed={only === 'overdue'} onClick={() => onOnly?.(only === 'overdue' ? undefined : 'overdue')}><i className="tile dirty overdue" /> Overdue</button>
        <button aria-pressed={only === 'attention'} onClick={() => onOnly?.(only === 'attention' ? undefined : 'attention')}><i className="tile occupied attention" /> Needs attention</button>
      </div>
      {overview.floors.map((row) => (
        <div key={row.floor} className="grid-row" data-faded={floor !== undefined && floor !== row.floor}>
          <span className="grid-floor">{row.floor}</span>
          <div className="grid-tiles">
            {row.rooms.map((tile) => (
              <button
                key={tile.number}
                className={[
                  !inGroup(tile, only) && 'dim',
                  'tile', tile.status,
                  tile.priority && 'priority', tile.overdue && 'overdue', tile.attention && 'attention',
                  tile.number === highlight && 'found',
                ].filter(Boolean).join(' ')}
                title={label(tile)}
                aria-label={label(tile)}
                onClick={() => onOpen(tile.number)}
              />
            ))}
          </div>
        </div>
      ))}
    </section>
  )
}
