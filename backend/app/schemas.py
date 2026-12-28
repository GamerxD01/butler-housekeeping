"""What the API accepts and returns. Kept separate from the tables so the API can stay stable."""

from datetime import date, datetime, time
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.models import Priority, RequestStatus, RoomStatus, TaskKind, TaskSource, TaskStatus


class TaskOut(BaseModel):
    id: int
    room_number: str
    kind: TaskKind
    title: str
    status: TaskStatus
    assignee: str | None
    source: TaskSource
    created_at: datetime
    guest_text: str | None = None  # the guest's own words, when the task came from a request


class RoomOut(BaseModel):
    number: str
    floor: int
    status: RoomStatus
    guest_name: str | None
    departs_on: date | None
    arriving_today: bool
    cleaned_by: str | None
    status_changed_at: datetime
    priority: Priority
    ready_by: datetime | None
    priority_reason: str | None
    open_tasks: list[TaskOut]
    deadline: datetime | None = None      # when it must be ready (ready-by, or today's check-in time)
    reasons: list[str] = []               # why it needs attention; empty = it doesn't
    suggested_cleaner: str | None = None  # only when a cleaning task has nobody on it


class RoomPage(BaseModel):
    rooms: list[RoomOut]
    total: int  # matching rooms in all pages


class Tile(BaseModel):
    """One square in the floor grid: just enough to colour it."""
    number: str
    status: RoomStatus
    priority: bool
    overdue: bool
    attention: bool


class FloorRow(BaseModel):
    floor: int
    rooms: list[Tile]


class Overview(BaseModel):
    summary: dict[str, int]
    floors: list[FloorRow]


class CleanerOut(BaseModel):
    name: str
    floor: int | None  # home floor; null = covers any floor
    open_jobs: int
    on_duty: bool = True


class CompleteTask(BaseModel):
    by: str | None = Field(None, description="Who cleaned it, when nobody was assigned")
    actor: str | None = Field(None, description="Who pressed the button, for the room's history")


class SendBack(BaseModel):
    reason: str | None = Field(None, max_length=80)


class ActivityOut(BaseModel):
    at: datetime
    action: str
    actor: str | None
    cleaner: str | None
    note: str | None


class StaffToday(BaseModel):
    name: str
    floor: int | None
    on_duty: bool
    open_jobs: int
    done: int
    late: int
    avg_minutes: int | None


class NoticeOut(BaseModel):
    id: int
    text: str
    created_at: datetime


class QueueItem(BaseModel):
    task: TaskOut
    room: RoomOut


class SetPriority(BaseModel):
    level: Priority
    ready_by: time | None = Field(default=None, description="Hotel local time today, e.g. 12:00")
    reason: str | None = Field(default=None, max_length=80)


class Config(BaseModel):
    hotel_tz: str
    check_in: str


class GuestRequestOut(BaseModel):
    id: int
    room_number: str
    text: str
    status: RequestStatus
    reason: str | None
    created_at: datetime
    tasks: list[TaskOut]


class CheckIn(BaseModel):
    guest_name: str | None = Field(default=None, max_length=80)


class AssignTask(BaseModel):
    assignee: str | None = Field(description="A name from /api/cleaners, or null to unassign.")


class TakeTask(BaseModel):
    cleaner: str


class NewGuestRequest(BaseModel):
    text: str = Field(min_length=1, max_length=1000)

    @field_validator("text")
    @classmethod
    def not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Write what you need before sending.")
        return value


class TaskFromRequest(BaseModel):
    title: str = Field(min_length=1, max_length=120)


class BookingEventIn(BaseModel):
    event_id: str = Field(min_length=1, max_length=100)
    type: Literal["checkout", "checkin"]
    room: str
    occurred_at: datetime


class BookingEventResult(BaseModel):
    event_id: str
    result: Literal["applied", "duplicate", "out_of_order", "unknown_room"]
