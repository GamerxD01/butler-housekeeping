import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import Board from './Board'
import GuestPage from './GuestPage'
import './styles.css'

// Two screens, so no router: /guest/<room> is the guest page, everything else is the staff board.
const guestRoom = window.location.pathname.match(/^\/guest\/([\w-]+)\/?$/)?.[1]

createRoot(document.getElementById('root')!).render(
  <StrictMode>{guestRoom ? <GuestPage roomNumber={guestRoom} /> : <Board />}</StrictMode>,
)
