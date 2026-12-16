import type { Overview, Tile } from './api'

type Props = {
  only?: string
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

export default function FloorGrid({ overview, floor, highlight, only, onOpen }: Props) {
  if (!overview) {
    return <div className="grid-panel" aria-busy="true"><div className="grid-skeleton" /></div>
  }
  return (
    <section className="grid-panel" aria-label="Rooms by floor">
      <div className="grid-legend" aria-hidden="true">
        <span><i className="tile dirty" /> Dirty</span>
        <span><i className="tile occupied" /> Occupied</span>
        <span><i className="tile ready" /> Ready</span>
        <span><i className="tile occupied priority" /> Priority</span>
        <span><i className="tile dirty overdue" /> Overdue</span>
        <span><i className="tile occupied attention" /> Needs attention</span>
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
