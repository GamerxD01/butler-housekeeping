// Types mirror backend/app/schemas.py.
export type RoomStatus = 'occupied' | 'dirty' | 'ready'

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

export type Room = {
  number: string
  floor: number
  status: RoomStatus
  guest_name: string | null
  departs_on: string | null
  arriving_today: boolean
  cleaned_by: string | null
  status_changed_at: string
  open_tasks: Task[]
}

export type GuestRequest = {
  id: number
  room_number: string
  text: string
  status: 'processed' | 'needs_review' | 'resolved'
  reason: string | null
  created_at: string
  tasks: Task[]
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
  return response.json() as Promise<T>
}

export const api = {
  rooms: () => call<Room[]>('/api/rooms'),
  room: (number: string) => call<Room>(`/api/rooms/${number}`),
  cleaners: () => call<string[]>('/api/cleaners'),
  checkOut: (number: string) => call<Room>(`/api/rooms/${number}/check-out`, { method: 'POST' }),
  checkIn: (number: string) => call<Room>(`/api/rooms/${number}/check-in`, { method: 'POST' }),
  assign: (taskId: number, assignee: string | null) =>
    call<Room>(`/api/tasks/${taskId}`, { method: 'PATCH', body: { assignee } }),
  take: (taskId: number, cleaner: string) =>
    call<Room>(`/api/tasks/${taskId}/take`, { method: 'POST', body: { cleaner } }),
  complete: (taskId: number) => call<Room>(`/api/tasks/${taskId}/complete`, { method: 'POST' }),
  sendRequest: (number: string, text: string) =>
    call<GuestRequest>(`/api/rooms/${number}/requests`, { method: 'POST', body: { text } }),
  requestsToReview: () => call<GuestRequest[]>('/api/requests?status=needs_review'),
  retry: (id: number) => call<GuestRequest>(`/api/requests/${id}/retry`, { method: 'POST' }),
  addTask: (id: number, title: string) =>
    call<GuestRequest>(`/api/requests/${id}/add-task`, { method: 'POST', body: { title } }),
  dismiss: (id: number) => call<GuestRequest>(`/api/requests/${id}/dismiss`, { method: 'POST' }),
}
