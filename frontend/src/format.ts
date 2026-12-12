import type { Room, Task } from './api'

const time = new Intl.DateTimeFormat(undefined, { hour: 'numeric', minute: '2-digit' })
const day = new Intl.DateTimeFormat(undefined, { weekday: 'short', day: 'numeric', month: 'short' })

function isSameDay(a: Date, b: Date) {
  return a.toDateString() === b.toDateString()
}

/** "10:40", "yesterday 18:20" or "Thu 10 Dec" */
export function when(iso: string): string {
  const date = new Date(iso)
  const today = new Date()
  const yesterday = new Date(today)
  yesterday.setDate(today.getDate() - 1)
  if (isSameDay(date, today)) return time.format(date)
  if (isSameDay(date, yesterday)) return `yesterday ${time.format(date)}`
  return day.format(date)
}

/** A date-only string such as "2026-12-13" → "today", "tomorrow" or "Sun 13 Dec" */
export function onDay(isoDate: string): string {
  const [y, m, d] = isoDate.split('-').map(Number)
  const date = new Date(y, m - 1, d)
  const today = new Date()
  const tomorrow = new Date(today)
  tomorrow.setDate(today.getDate() + 1)
  if (isSameDay(date, today)) return 'today'
  if (isSameDay(date, tomorrow)) return 'tomorrow'
  return day.format(date)
}

export function today(): string {
  return day.format(new Date())
}

export const cleaningTask = (room: Room): Task | undefined => room.open_tasks.find((t) => t.kind === 'cleaning')
export const requests = (room: Room): Task[] => room.open_tasks.filter((t) => t.kind === 'request')
export const notes = (room: Room): Task[] => room.open_tasks.filter((t) => t.kind === 'note')

/** The two short lines shown for a room on the board. */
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

/** How many rooms each cleaner has open work in, so a supervisor can spread the load. */
export function roomsPerCleaner(rooms: Room[]): Record<string, number> {
  const counts: Record<string, number> = {}
  for (const room of rooms) {
    const people = new Set(room.open_tasks.map((t) => t.assignee).filter((name): name is string => !!name))
    for (const name of people) counts[name] = (counts[name] ?? 0) + 1
  }
  return counts
}

export function roomCount(n = 0): string {
  return n === 0 ? 'no rooms' : n === 1 ? '1 room' : `${n} rooms`
}
