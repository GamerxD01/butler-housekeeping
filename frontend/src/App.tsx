import { useEffect, useState } from 'react'
import { api } from './api'
import CleanerView from './CleanerView'
import { setHotelZone } from './format'
import Manager from './Manager'
import WhoPage, { MANAGER } from './WhoPage'

const KEY = 'housekeeping.user'

// Not a log-in: the brief asks for a link anyone can use without an account.
// The phone just remembers whose view to show. Real staff accounts are a next step.
function remembered(): string | null {
  try {
    return localStorage.getItem(KEY)
  } catch {
    return null
  }
}

function remember(user: string | null) {
  try {
    if (user) localStorage.setItem(KEY, user)
    else localStorage.removeItem(KEY)
  } catch {
    // Private browsing can block storage; the choice then lasts until the page is closed.
  }
}

export default function App() {
  const [user, setUser] = useState<string | null>(remembered)
  const [ready, setReady] = useState(false)

  // Times are shown in the hotel's time zone; fall back to the phone's if the server can't be reached.
  useEffect(() => {
    api.config().then((c) => setHotelZone(c.hotel_tz)).catch(() => null).finally(() => setReady(true))
  }, [])

  const choose = (next: string | null) => {
    remember(next)
    setUser(next)
  }

  if (!ready) return null
  if (!user) return <WhoPage onChoose={choose} />
  if (user === MANAGER) return <Manager onSwitch={() => choose(null)} />
  return <CleanerView name={user} onSwitch={() => choose(null)} />
}
