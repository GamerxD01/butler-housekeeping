"""The housekeeping rules. Routes call these; nothing here knows about HTTP requests.

    occupied --check out--> dirty (+ cleaning task) --task completed--> ready --check in--> occupied
"""

from datetime import datetime, timezone

from fastapi import HTTPException
from sqlmodel import Session, select

from app import ai
from app.models import (
    BookingEvent,
    GuestRequest,
    RequestStatus,
    Room,
    RoomStatus,
    Task,
    TaskKind,
    TaskSource,
    TaskStatus,
    utcnow,
)

CLEANERS = ["Asha", "Ravi", "Meena", "Joseph"]


# ---------- lookups ----------

def get_room(session: Session, number: str) -> Room:
    room = session.get(Room, number)
    if room is None:
        raise HTTPException(404, f"Room {number} doesn't exist.")
    return room


def get_task(session: Session, task_id: int) -> Task:
    task = session.get(Task, task_id)
    if task is None:
        raise HTTPException(404, f"Task {task_id} doesn't exist.")
    return task


def get_request(session: Session, request_id: int) -> GuestRequest:
    request = session.get(GuestRequest, request_id)
    if request is None:
        raise HTTPException(404, f"Guest request {request_id} doesn't exist.")
    return request


def open_tasks(session: Session, room_number: str, kind: TaskKind | None = None) -> list[Task]:
    query = select(Task).where(Task.room_number == room_number, Task.status == TaskStatus.open)
    if kind is not None:
        query = query.where(Task.kind == kind)
    return list(session.exec(query))


# ---------- room changes ----------

def _set_status(room: Room, status: RoomStatus, at: datetime) -> None:
    room.status = status
    room.status_changed_at = at
    room.last_event_at = at


def check_out(session: Session, room: Room, at: datetime) -> None:
    """The guest leaves: the room needs cleaning, and the guest's open requests and notes no longer apply."""
    for task in open_tasks(session, room.number):
        if task.kind in (TaskKind.request, TaskKind.note):
            task.status = TaskStatus.done
            task.completed_at = at
    if not open_tasks(session, room.number, TaskKind.cleaning):
        session.add(Task(room_number=room.number, kind=TaskKind.cleaning, title="Clean the room", created_at=at))
    _set_status(room, RoomStatus.dirty, at)
    room.guest_name = None
    room.departs_on = None
    room.cleaned_by = None


def check_in(session: Session, room: Room, at: datetime, guest_name: str | None = None) -> None:
    _set_status(room, RoomStatus.occupied, at)
    room.guest_name = guest_name
    room.arriving_today = False


def complete_task(session: Session, task: Task, at: datetime) -> None:
    if task.status == TaskStatus.done:
        raise HTTPException(409, "This task is already done.")
    task.status = TaskStatus.done
    task.completed_at = at
    if task.kind == TaskKind.cleaning:
        room = get_room(session, task.room_number)
        if room.status == RoomStatus.dirty:
            _set_status(room, RoomStatus.ready, at)
            room.cleaned_by = task.assignee


def assign_task(task: Task, assignee: str | None) -> None:
    if assignee is not None and assignee not in CLEANERS:
        raise HTTPException(422, f"{assignee} is not on the cleaner list. Choose one of: {', '.join(CLEANERS)}.")
    if task.status == TaskStatus.done:
        raise HTTPException(409, "This task is already done, so it can't be reassigned.")
    task.assignee = assignee


def take_task(task: Task, cleaner: str) -> None:
    """A cleaner picks up unassigned work. Unlike assign_task, it never takes work from someone else."""
    if task.assignee is not None and task.assignee != cleaner:
        raise HTTPException(409, f"{task.assignee} already took this. Pick another room.")
    assign_task(task, cleaner)


# ---------- booking updates (may repeat or arrive late) ----------

def to_utc(moment: datetime) -> datetime:
    """Booking systems may send any offset (or none, which we read as UTC)."""
    if moment.tzinfo is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def apply_booking_event(session: Session, event_id: str, type_: str, room_number: str, occurred_at: datetime) -> str:
    """Returns what happened: applied, duplicate, out_of_order or unknown_room."""
    if session.get(BookingEvent, event_id) is not None:
        return "duplicate"
    occurred_at = to_utc(occurred_at)
    room = session.get(Room, room_number)
    if room is None:
        result = "unknown_room"
    elif room.last_event_at is not None and occurred_at <= room.last_event_at:
        # Something newer already happened to this room, so this update is stale.
        result = "out_of_order"
    else:
        if type_ == "checkout":
            check_out(session, room, occurred_at)
        else:
            check_in(session, room, occurred_at)
        result = "applied"
    session.add(BookingEvent(event_id=event_id, type=type_, room_number=room_number, occurred_at=occurred_at, result=result))
    return result


# ---------- guest requests ----------

def interpret_request(session: Session, request: GuestRequest) -> None:
    """Ask the AI to turn the guest's words into tasks and notes.

    The request row is already saved, so whatever happens here the guest's words stay on file.
    Anything the AI is unsure about, or any failure, puts the request in front of a person.
    """
    try:
        result = ai.interpret_request(request.text)
    except ai.AIUnavailable as error:
        request.status = RequestStatus.needs_review
        request.reason = str(error)
        return

    for item in result.items:
        kind = TaskKind.note if item.kind == "note" else TaskKind.request
        session.add(Task(room_number=request.room_number, kind=kind, title=item.title,
                         source=TaskSource.guest, request_id=request.id))
    if result.needs_review:
        request.status = RequestStatus.needs_review
        request.reason = result.reason
    else:
        request.status = RequestStatus.processed
        request.reason = None


def tasks_for_request(session: Session, request_id: int) -> list[Task]:
    return list(session.exec(select(Task).where(Task.request_id == request_id).order_by(Task.id)))


def now() -> datetime:
    return utcnow()
