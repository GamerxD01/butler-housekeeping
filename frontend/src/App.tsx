import { useState } from 'react'
import Board from './Board'
import CleanerView from './CleanerView'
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

  const choose = (next: string | null) => {
    remember(next)
    setUser(next)
  }

  if (!user) return <WhoPage onChoose={choose} />
  if (user === MANAGER) return <Board onSwitch={() => choose(null)} />
  return <CleanerView name={user} onSwitch={() => choose(null)} />
}
