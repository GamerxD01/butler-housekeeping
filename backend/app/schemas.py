"""What the API accepts and returns. Kept separate from the tables so the API can stay stable."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.models import RequestStatus, RoomStatus, TaskKind, TaskSource, TaskStatus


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
    open_tasks: list[TaskOut]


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
