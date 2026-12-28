import type { Activity, Room, Task } from './api'

// Times are shown in the hotel's time zone (from /api/config), so "ready by 12:00" means the same thing to everyone.
let zone: string | undefined
export function setHotelZone(name: string) {
  zone = name
}

const fmt = (options: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat(undefined, { ...options, timeZone: zone })
const dayKey = (date: Date) => fmt({ year: 'numeric', month: 'numeric', day: 'numeric' }).format(date)

/** "10:40", "yesterday 18:20" or "Thu 10 Dec" */
export function when(iso: string): string {
  const date = new Date(iso)
  const yesterday = new Date(Date.now() - 864e5)
  const clock = fmt({ hour: 'numeric', minute: '2-digit' }).format(date)
  if (dayKey(date) === dayKey(new Date())) return clock
  if (dayKey(date) === dayKey(yesterday)) return `yesterday ${clock}`
  return fmt({ weekday: 'short', day: 'numeric', month: 'short' }).format(date)
}

/** A date-only string such as "2026-12-13" → "today", "tomorrow" or "Sun 13 Dec" */
export function onDay(isoDate: string): string {
  const [y, m, d] = isoDate.split('-').map(Number)
  const date = new Date(y, m - 1, d)
  const today = new Date()
  const tomorrow = new Date(today.getTime() + 864e5)
  if (date.toDateString() === today.toDateString()) return 'today'
  if (date.toDateString() === tomorrow.toDateString()) return 'tomorrow'
  return new Intl.DateTimeFormat(undefined, { weekday: 'short', day: 'numeric', month: 'short' }).format(date)
}

export function today(): string {
  return fmt({ weekday: 'short', day: 'numeric', month: 'short' }).format(new Date())
}

const AT_RISK_MS = 45 * 60e3 // same as AT_RISK in housekeeping.py

/** "Ready by 12:00, 1h 40m left" / "Ready by 12:00, 25m overdue", and whether to show it in red. */
export function countdown(deadline: string): { text: string; late: boolean } {
  const due = new Date(deadline)
  const left = due.getTime() - Date.now()
  const span = (ms: number) => {
    const minutes = Math.max(1, Math.round(Math.abs(ms) / 60e3))
    return minutes >= 60 ? `${Math.floor(minutes / 60)}h ${minutes % 60}m` : `${minutes}m`
  }
  const by = `Ready by ${fmt({ hour: 'numeric', minute: '2-digit' }).format(due)}`
  return left < 0 ? { text: `${by}, ${span(left)} overdue`, late: true } : { text: `${by}, ${span(left)} left`, late: left <= AT_RISK_MS }
}

/** Short labels for the reasons from needs_attention() in housekeeping.py. */
export const REASONS: Record<string, string> = {
  escalated: 'Escalated',
  overdue: 'Overdue',
  at_risk: 'At risk',
  priority: 'Priority',
  arriving_not_ready: 'Guest arriving',
  unassigned: 'Nobody on it',
  dirty_too_long: 'Dirty 2h+',
  open_request: 'Guest request',
  request_to_check: 'Request to check',
}

export const cleaningTask = (room: Room): Task | undefined => room.open_tasks.find((t) => t.kind === 'cleaning')
export const requests = (room: Room): Task[] => room.open_tasks.filter((t) => t.kind === 'request')
export const notes = (room: Room): Task[] => room.open_tasks.filter((t) => t.kind === 'note')
/** The first open task nobody is on (cleaning first), for one-tap assign or take. */
export const freeTask = (room: Room): Task | undefined =>
  room.open_tasks.find((t) => t.kind === 'cleaning' && !t.assignee) ?? room.open_tasks.find((t) => t.kind === 'request' && !t.assignee)
/** Who is working in the room, from its open tasks. */
export const assignees = (room: Room): string[] =>
  [...new Set(room.open_tasks.filter((t) => t.kind !== 'note' && t.assignee).map((t) => t.assignee as string))]

/** The two short lines shown for a room in a list. */
export function summary(room: Room): [string, string] {
  if (room.status === 'dirty') {
    const task = cleaningTask(room)
    return [task?.assignee ? `Assigned to ${task.assignee}` : 'No cleaner yet', `Checked out ${when(room.status_changed_at)}`]
  }
  if (room.status === 'occupied') {
    const count = requests(room).length
    const first = count === 0 ? 'No requests' : count === 1 ? '1 open request' : `${count} open requests`
    const note = notes(room)[0]
    const second = note ? note.title : room.departs_on ? `Leaves ${onDay(room.departs_on)}` : 'Guest in room'
    return [first, second]
  }
  return [room.cleaned_by ? `Cleaned by ${room.cleaned_by}` : 'Clean', `Ready since ${when(room.status_changed_at)}`]
}

/** "103" = that room, "3" or "3xx" = floor 3, anything else = a guest's name. Same rule as parse_search() on the server. */
export function parseSearch(text: string): { room?: string; floor?: number; q?: string } {
  const value = text.trim().toLowerCase()
  if (/^\d{3,4}$/.test(value)) return { room: value }
  const floor = value.match(/^(\d{1,2})(xx)?$/)
  if (floor) return { floor: Number(floor[1]) }
  return value ? { q: value } : {}
}

export function jobCount(n = 0): string {
  return n === 0 ? 'no jobs' : n === 1 ? '1 job' : `${n} jobs`
}

/** "14:05" in the hotel's time zone, 24-hour, for <input type="time">. */
export function hotelClock(date: Date): string {
  return fmt({ hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(date)
}

/** Needs attention is shown in sections, most urgent first. A room goes in the first section it qualifies for,
 *  so it appears once, and rooms inside a section are in room-number order. */
const SECTIONS: [string, string][] = [
  ['escalated', 'Escalated: overdue 15+ min'],
  ['overdue', 'Overdue'],
  ['at_risk', 'At risk, under 45 min'],
  ['arriving_not_ready', 'Guest arriving, not ready'],
  ['priority', 'Priority'],
  ['request_to_check', 'Requests to check'],
  ['open_request', 'Guest requests'],
  ['unassigned', 'Nobody on it'],
  ['dirty_too_long', 'Dirty over 2 hours'],
]

export type Section = { key: string; label: string; rooms: Room[] }

export function groupAttention(rooms: Room[]): Section[] {
  const byKey = new Map<string, Room[]>(SECTIONS.map(([key]) => [key, []]))
  for (const room of rooms) {
    const key = SECTIONS.find(([k]) => room.reasons.includes(k))?.[0]
    if (key) byKey.get(key)!.push(room)
  }
  return SECTIONS
    .map(([key, label]) => ({ key, label, rooms: byKey.get(key)!.sort((a, b) => Number(a.number) - Number(b.number)) }))
    .filter((s) => s.rooms.length > 0)
}

/** The search box rule (see parseSearch) applied to a list already on screen: a room number, a floor,
 *  or text matching the guest, the cleaner or the priority reason. */
export function matchesSearch(room: Room, text: string): boolean {
  const s = parseSearch(text)
  if (s.room) return room.number.startsWith(s.room)
  if (s.floor !== undefined) return s.floor > 10 ? room.number.startsWith(text.trim()) : room.floor === s.floor
  if (!s.q) return true
  const words = [room.guest_name, room.priority_reason, ...assignees(room), ...room.open_tasks.map((t) => t.title)]
  return words.some((w) => w?.toLowerCase().includes(s.q!))
}

/** A line of a room's history, e.g. "Moved to Ravi automatically, from Meena". */
export function historyLine(a: Activity): string {
  const who = a.cleaner ?? ''
  const viaBooking = a.actor === 'Booking system' ? ' (booking system)' : ''
  switch (a.action) {
    case 'checked_out': return `Checked out${viaBooking}`
    case 'checked_in': return `Checked in${a.note ? `: ${a.note}` : ''}${viaBooking}`
    case 'assigned': return `Given to ${who}${a.note ? `, ${a.note}` : ''}`
    case 'unassigned': return `Taken off ${who}`
    case 'taken': return `${who} took it`
    case 'given': return `Given to ${who} automatically`
    case 'moved': return `Moved to ${who} automatically${a.note ? `, ${a.note}` : ''}`
    case 'cleaned':
      return `Cleaned by ${who}${a.actor && a.actor !== who ? ` (marked by ${a.actor})` : ''}${a.note ? `, ${a.note}` : ''}`
    case 'done': return `${a.note ?? 'Request'}: done by ${who || a.actor}`
    case 'sent_back': return `Sent back to cleaning${a.note ? `: ${a.note}` : ''}${who ? `, to ${who}` : ''}`
    case 'released': return `Back in the pool: ${who} went home`
    case 'priority': return `Priority: ${a.note}`
    default: return a.action
  }
}
