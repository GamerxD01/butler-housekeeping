# Note for the reviewers (draft: edit before sending)

## Decisions

- **One rule, one place.** Every room change goes through `backend/app/housekeeping.py`. A check-out from the board
  and a check-out from a booking update run the same function, so they can't drift apart.
- **The guest's words are saved before the AI runs.** If the AI fails, times out, answers in the wrong shape,
  or is unsure, the request lands in "Requests to check" with the exact message and a reason.
  Clear parts are still added; unclear parts are never guessed. The AI never chooses the room:
  it comes from the guest page's address.
- **Notes and tasks are one table.** "Skip cleaning today" is a task of kind `note`. It shows on the room and
  clears when the guest checks out, so no extra table is needed.
- **Booking updates:** a repeated `event_id` is ignored; an update older than the room's latest change is ignored.
  Board actions count as changes too, so a late update can't undo what staff just did.
- **Phone first.** One main action per sheet, 44 px+ touch targets, check-out needs a second tap,
  loading, empty and error states on every screen.
- **Left out on purpose:** log-in, editing rooms and cleaners, undo, live push updates (the board refreshes
  every 15 seconds and when the tab regains focus).

## What I'd do next

- Push updates (server-sent events) instead of polling.
- Staff log-in, so "who did it" comes from the account, not a button.
- A log of every change to a room, which would also make undo safe.
- Database migrations (Alembic) instead of `create_all`.

## How I used AI tools

[Write this in your own words: which tools you used, for what, and what you checked or changed yourself.]
