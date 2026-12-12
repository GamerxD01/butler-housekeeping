"""Database tables. Four of them, kept deliberately small.

Room          one row per hotel room; `status` is what the board groups by.
Task          work or a note attached to a room (cleaning, a guest request, a guest note).
GuestRequest  the guest's exact words, stored before any AI runs, so nothing is lost.
BookingEvent  every booking update we have seen, used to ignore repeats and late arrivals.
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


class RequestStatus(str, Enum):
    processed = "processed"        # AI turned it into tasks/notes
    needs_review = "needs_review"  # a person has to read it
    resolved = "resolved"          # a person handled it


class Room(SQLModel, table=True):
    number: str = Field(primary_key=True, max_length=10)
    floor: int
    status: RoomStatus
    guest_name: str | None = None
    departs_on: date | None = None
    arriving_today: bool = False
    cleaned_by: str | None = None
    status_changed_at: datetime = Field(default_factory=utcnow)
    # Time of the newest booking change applied to this room; older updates are ignored.
    last_event_at: datetime | None = None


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
    kind: TaskKind
    title: str
    status: TaskStatus = TaskStatus.open
    assignee: str | None = None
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
