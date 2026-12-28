"""Database tables, kept deliberately small.

Room          one row per hotel room; `status` is what the board groups by, `priority` and
              `ready_by` mark a promise to the next guest.
Task          work or a note attached to a room (cleaning, a guest request, a guest note).
GuestRequest  the guest's exact words, stored before any AI runs, so nothing is lost.
BookingEvent  every booking update we have seen, used to ignore repeats and late arrivals.
Notice        a message on a cleaner's phone, e.g. "Room 305 is yours now: overdue".
Activity      who did what to which room, and when: the room's history and the staff report.
OffDuty       cleaners sent home for the day; they get no new work until they are back.
"""

from datetime import date, datetime, timezone
from enum import Enum

from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class RoomStatus(str, Enum):
    occupied = "occupied"
    dirty = "dirty"
    ready = "ready"


class TaskKind(str, Enum):
    cleaning = "cleaning"  # created by check-out
    request = "request"    # something a guest asked for
    note = "note"          # something to remember, e.g. "skip cleaning today"


class TaskStatus(str, Enum):
    open = "open"
    done = "done"


class TaskSource(str, Enum):
    system = "system"
    guest = "guest"
    staff = "staff"


class Priority(str, Enum):
    normal = "normal"
    high = "high"
    urgent = "urgent"


class RequestStatus(str, Enum):
    processed = "processed"        # AI turned it into tasks/notes
    needs_review = "needs_review"  # a person has to read it
    resolved = "resolved"          # a person handled it


class Room(SQLModel, table=True):
    number: str = Field(primary_key=True, max_length=10)
    floor: int = Field(index=True)
    status: RoomStatus = Field(index=True)
    guest_name: str | None = None
    departs_on: date | None = None
    arriving_today: bool = Field(default=False, index=True)
    cleaned_by: str | None = None
    status_changed_at: datetime = Field(default_factory=utcnow)
    # Time of the newest booking change applied to this room; older updates are ignored.
    last_event_at: datetime | None = None
    # A promise about the next guest, e.g. "Paid early check-in, ready by 12:00".
    # Kept on the room (not the task) because it is often set before the cleaning task exists.
    priority: Priority = Field(default=Priority.normal, index=True)
    ready_by: datetime | None = Field(default=None, index=True)
    priority_reason: str | None = Field(default=None, max_length=80)


class GuestRequest(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    room_number: str = Field(foreign_key="room.number", index=True)
    text: str
    status: RequestStatus = RequestStatus.needs_review
    reason: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


class Task(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    room_number: str = Field(foreign_key="room.number", index=True)
    kind: TaskKind = Field(index=True)
    title: str
    status: TaskStatus = Field(default=TaskStatus.open, index=True)
    assignee: str | None = Field(default=None, index=True)
    source: TaskSource = TaskSource.system
    request_id: int | None = Field(default=None, foreign_key="guestrequest.id")
    created_at: datetime = Field(default_factory=utcnow)
    completed_at: datetime | None = None


class BookingEvent(SQLModel, table=True):
    event_id: str = Field(primary_key=True)
    type: str
    room_number: str
    occurred_at: datetime
    result: str
    received_at: datetime = Field(default_factory=utcnow)


class Notice(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    cleaner: str = Field(index=True)
    text: str
    seen: bool = Field(default=False, index=True)
    created_at: datetime = Field(default_factory=utcnow)


class Activity(SQLModel, table=True):
    """One line of history. `actor` did it; `cleaner` is who it concerns (e.g. who a room was given to)."""
    id: int | None = Field(default=None, primary_key=True)
    at: datetime = Field(default_factory=utcnow, index=True)
    room_number: str = Field(index=True)
    task_id: int | None = Field(default=None, index=True)
    action: str  # checked_out, checked_in, assigned, unassigned, taken, given, moved, cleaned, done, sent_back, released, priority
    actor: str | None = None
    cleaner: str | None = Field(default=None, index=True)
    note: str | None = None


class OffDuty(SQLModel, table=True):
    name: str = Field(primary_key=True)
    since: datetime = Field(default_factory=utcnow)
