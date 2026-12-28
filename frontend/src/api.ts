// Types mirror backend/app/schemas.py.
export type RoomStatus = 'occupied' | 'dirty' | 'ready'
export type Priority = 'normal' | 'high' | 'urgent'

export type Task = {
  id: number
  room_number: string
  kind: 'cleaning' | 'request' | 'note'
  title: string
  status: 'open' | 'done'
  assignee: string | null
  source: 'system' | 'guest' | 'staff'
  created_at: string
  guest_text: string | null
}

export type Notice = { id: number; text: string; created_at: string }

export type Room = {
  number: string
  floor: number
  status: RoomStatus
  guest_name: string | null
  departs_on: string | null
  arriving_today: boolean
  cleaned_by: string | null
  status_changed_at: string
  priority: Priority
  ready_by: string | null
  priority_reason: string | null
  open_tasks: Task[]
  deadline: string | null // when it must be ready
  reasons: string[] // why it needs attention; empty = it doesn't
  suggested_cleaner: string | null
}

export type RoomPage = { rooms: Room[]; total: number }

export type Tile = { number: string; status: RoomStatus; priority: boolean; overdue: boolean; attention: boolean }
export type Summary = {
  dirty: number; ready: number; occupied: number; unassigned: number
  priority: number; overdue: number; attention: number; to_check: number
}
export type Overview = { summary: Summary; floors: { floor: number; rooms: Tile[] }[] }

export type Cleaner = { name: string; floor: number | null; open_jobs: number; on_duty: boolean }
/** One line of a room's history. `actor` did it; `cleaner` is who it concerns. */
export type Activity = { at: string; action: string; actor: string | null; cleaner: string | null; note: string | null }
export type StaffRow = {
  name: string; floor: number | null; on_duty: boolean; open_jobs: number; done: number; late: number
  avg_minutes: number | null
}
export type QueueItem = { task: Task; room: Room }
export type Config = { hotel_tz: string; check_in: string }

export type GuestRequest = {
  id: number
  room_number: string
  text: string
  status: 'processed' | 'needs_review' | 'resolved'
  reason: string | null
  created_at: string
  tasks: Task[]
}

export type RoomFilters = {
  q?: string
  status?: RoomStatus
  floor?: number
  cleaner?: string
  priority?: boolean
  arriving?: boolean
  unassigned?: boolean
  attention?: boolean
  limit?: number
  offset?: number
}

/** Error with a message that is safe to show to staff. */
export class ApiError extends Error {}

async function call<T>(path: string, options: { method?: string; body?: unknown } = {}): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, {
      method: options.method ?? 'GET',
      headers: options.body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
    })
  } catch {
    throw new ApiError("Can't reach the server. Check the Wi-Fi, then try again.")
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    const detail = body?.detail
    // FastAPI sends a sentence for our own errors and a list for validation errors.
    const message = typeof detail === 'string' ? detail : detail?.[0]?.msg?.replace(/^Value error, /, '')
    throw new ApiError(message ?? `Something went wrong (error ${response.status}). Try again.`)
  }
  return (response.status === 204 ? undefined : response.json()) as Promise<T>
}

/** Turns {floor: 3, priority: true, q: ''} into "?floor=3&priority=true", skipping empty values. */
function query(params: Record<string, string | number | boolean | undefined>): string {
  const pairs = Object.entries(params).filter(([, v]) => v !== undefined && v !== '' && v !== false)
  return pairs.length ? '?' + new URLSearchParams(pairs.map(([k, v]) => [k, String(v)])).toString() : ''
}

export const api = {
  config: () => call<Config>('/api/config'),
  overview: () => call<Overview>('/api/overview'),
  rooms: (filters: RoomFilters = {}) => call<RoomPage>(`/api/rooms${query(filters)}`),
  room: (number: string) => call<Room>(`/api/rooms/${number}`),
  attention: (filters: { cleaner?: string; floor?: number; reason?: string } = {}) =>
    call<Room[]>(`/api/attention${query(filters)}`),
  cleaners: () => call<Cleaner[]>('/api/cleaners'),
  queue: (name: string) => call<QueueItem[]>(`/api/cleaners/${encodeURIComponent(name)}/queue`),
  nextJob: (name: string) => call<QueueItem[]>(`/api/cleaners/${encodeURIComponent(name)}/next`, { method: 'POST' }),
  notices: (name: string) => call<Notice[]>(`/api/cleaners/${encodeURIComponent(name)}/notices`),
  noticeSeen: (id: number) => call<void>(`/api/notices/${id}/seen`, { method: 'POST' }),
  checkOut: (number: string) => call<Room>(`/api/rooms/${number}/check-out`, { method: 'POST' }),
  checkIn: (number: string) => call<Room>(`/api/rooms/${number}/check-in`, { method: 'POST' }),
  setPriority: (number: string, level: Priority, readyBy: string | null, reason: string) =>
    call<Room>(`/api/rooms/${number}/priority`, { method: 'POST', body: { level, ready_by: readyBy || null, reason } }),
  clearPriority: (number: string) => call<Room>(`/api/rooms/${number}/priority`, { method: 'DELETE' }),
  assign: (taskId: number, assignee: string | null) =>
    call<Room>(`/api/tasks/${taskId}`, { method: 'PATCH', body: { assignee } }),
  take: (taskId: number, cleaner: string) =>
    call<Room>(`/api/tasks/${taskId}/take`, { method: 'POST', body: { cleaner } }),
  complete: (taskId: number, by: { by?: string; actor?: string } = {}) =>
    call<Room>(`/api/tasks/${taskId}/complete`, { method: 'POST', body: by }),
  history: (number: string) => call<Activity[]>(`/api/rooms/${number}/history`),
  sendBack: (number: string, reason: string) =>
    call<Room>(`/api/rooms/${number}/send-back`, { method: 'POST', body: { reason: reason || null } }),
  offShift: (name: string) =>
    call<{ released: number }>(`/api/cleaners/${encodeURIComponent(name)}/off-shift`, { method: 'POST' }),
  onShift: (name: string) => call<void>(`/api/cleaners/${encodeURIComponent(name)}/on-shift`, { method: 'POST' }),
  staffToday: () => call<StaffRow[]>('/api/staff/today'),
  sendRequest: (number: string, text: string) =>
    call<GuestRequest>(`/api/rooms/${number}/requests`, { method: 'POST', body: { text } }),
  requestsToReview: () => call<GuestRequest[]>('/api/requests?status=needs_review'),
  retry: (id: number) => call<GuestRequest>(`/api/requests/${id}/retry`, { method: 'POST' }),
  addTask: (id: number, title: string) =>
    call<GuestRequest>(`/api/requests/${id}/add-task`, { method: 'POST', body: { title } }),
  dismiss: (id: number) => call<GuestRequest>(`/api/requests/${id}/dismiss`, { method: 'POST' }),
  resetDemo: () => call<void>('/api/demo/reset', { method: 'POST' }),
}
