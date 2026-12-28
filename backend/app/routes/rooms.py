from fastapi import APIRouter, Depends, HTTPException, Query
from sqlmodel import Session, select

from app import housekeeping as hk
from app.db import get_session
from app.models import GuestRequest, Room, RoomStatus, Task, TaskKind
from app.schemas import (
    ActivityOut, CheckIn, GuestRequestOut, NewGuestRequest, RoomOut, RoomPage, SendBack, SetPriority, TaskOut,
)

router = APIRouter(prefix="/api/rooms", tags=["rooms"])


def task_out(task: Task, requests: dict[int, GuestRequest]) -> TaskOut:
    request = requests.get(task.request_id) if task.request_id else None
    return TaskOut(**task.model_dump(), guest_text=request.text if request else None)


def rooms_out(session: Session, rooms: list[Room]) -> list[RoomOut]:
    """Rooms with their open tasks, why they need attention, and who could take them. A few queries per call,
    whatever the number of rooms."""
    now = hk.now()
    tasks = hk.open_tasks_by_room(session, [room.number for room in rooms])
    request_ids = {t.request_id for room_tasks in tasks.values() for t in room_tasks if t.request_id}
    requests = {r.id: r for r in session.exec(select(GuestRequest).where(GuestRequest.id.in_(request_ids)))}
    to_check = hk.rooms_to_check(session)
    # Cleaning and guest requests both need a person; notes don't.
    is_free = lambda t: t.kind != TaskKind.note and t.assignee is None  # noqa: E731
    reasons = {room.number: hk.needs_attention(room, tasks[room.number], room.number in to_check, now) for room in rooms}
    # A free job needs someone; an escalated job held too long may need someone else.
    holder = lambda room: next((t.assignee for t in tasks[room.number] if t.kind != TaskKind.note and t.assignee), None)  # noqa: E731
    wanted = [room for room in rooms if any(is_free(t) for t in tasks[room.number]) or
              ("escalated" in reasons[room.number] and holder(room))]
    load = hk.workload(session) if wanted else {}
    off = hk.off_duty(session, now) if wanted else set()
    out = []
    for room in rooms:
        room_tasks = tasks[room.number]
        suggested = None
        if any(is_free(t) for t in room_tasks):
            suggested = hk.suggest_cleaner(room, load, off)
        elif room in wanted:
            suggested = hk.suggest_cleaner(room, load, off | {holder(room)})
        out.append(RoomOut(
            **room.model_dump(),
            open_tasks=[task_out(t, requests) for t in room_tasks],
            deadline=hk.deadline(room, now),
            reasons=reasons[room.number],
            suggested_cleaner=suggested,
        ))
    return out


def request_out(session: Session, request: GuestRequest) -> GuestRequestOut:
    tasks = [task_out(t, {request.id: request}) for t in hk.tasks_for_request(session, request.id)]
    return GuestRequestOut(**request.model_dump(), tasks=tasks)


@router.get("", response_model=RoomPage)
def list_rooms(
    q: str | None = Query(None, description='"103" = that room, "3" or "3xx" = floor 3, text = guest name'),
    status: RoomStatus | None = None,
    floor: int | None = None,
    cleaner: str | None = Query(None, description="Rooms with open work for this cleaner"),
    priority: bool = Query(False, description="Only priority rooms"),
    arriving: bool = Query(False, description="Only rooms with a guest arriving today"),
    unassigned: bool = Query(False, description="Only dirty rooms nobody is cleaning"),
    attention: bool = Query(False, description="Only rooms that need attention"),
    limit: int = Query(25, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session: Session = Depends(get_session),
):
    """Rooms matching the filters, one page at a time. Filtering runs in the database.
    Priority rooms first, then rooms with a guest arriving today, then by floor and number."""
    only = {a.room.number for a in hk.attention_list(session, hk.now())} if attention else None
    rooms, total = hk.filter_rooms(session, q=q, status=status, floor=floor, cleaner=cleaner, priority=priority,
                                   arriving=arriving, unassigned=unassigned, only=only, limit=limit, offset=offset)
    return RoomPage(rooms=rooms_out(session, rooms), total=total)


@router.get("/{number}", response_model=RoomOut)
def get_room(number: str, session: Session = Depends(get_session)):
    return rooms_out(session, [hk.get_room(session, number)])[0]


@router.post("/{number}/priority", response_model=RoomOut)
def set_priority(number: str, body: SetPriority, session: Session = Depends(get_session)):
    """Mark a room high or urgent, optionally with a ready-by time today (hotel time) and a reason.
    Its cleaning job then goes to the top of the cleaner's queue."""
    room = hk.get_room(session, number)
    now = hk.now()
    hk.set_priority(room, body.level, body.ready_by, body.reason, now)
    hk.log(session, number, "priority", now, actor="Manager", note=hk.priority_text(room))
    session.commit()
    return rooms_out(session, [room])[0]


@router.delete("/{number}/priority", response_model=RoomOut)
def clear_priority(number: str, session: Session = Depends(get_session)):
    room = hk.get_room(session, number)
    hk.clear_priority(room)
    hk.log(session, number, "priority", hk.now(), actor="Manager", note="Back to normal")
    session.commit()
    return rooms_out(session, [room])[0]


@router.post("/{number}/send-back", response_model=RoomOut)
def send_back(number: str, body: SendBack | None = None, session: Session = Depends(get_session)):
    """A ready room failed inspection: back to dirty, and the cleaner who did it is asked to go back."""
    room = hk.get_room(session, number)
    hk.send_back(session, room, body.reason if body else None, hk.now())
    session.commit()
    return rooms_out(session, [room])[0]


@router.get("/{number}/history", response_model=list[ActivityOut])
def history(number: str, session: Session = Depends(get_session)):
    """What happened to the room, newest first (the last 30 things)."""
    return [ActivityOut(at=hk.to_utc(a.at), action=a.action, actor=a.actor, cleaner=a.cleaner, note=a.note)
            for a in hk.history(session, number)]


@router.post("/{number}/check-out", response_model=RoomOut)
def check_out(number: str, session: Session = Depends(get_session)):
    """The guest leaves. The room becomes dirty and a cleaning task is created."""
    room = hk.get_room(session, number)
    if room.status != RoomStatus.occupied:
        raise HTTPException(409, f"Room {number} is {room.status.value}, so there is no guest to check out.")
    hk.check_out(session, room, hk.now())
    session.commit()
    return rooms_out(session, [room])[0]


@router.post("/{number}/check-in", response_model=RoomOut)
def check_in(number: str, body: CheckIn | None = None, session: Session = Depends(get_session)):
    """A new guest arrives. Only a ready room can be checked in."""
    room = hk.get_room(session, number)
    if room.status != RoomStatus.ready:
        raise HTTPException(409, f"Room {number} is {room.status.value}. Only a ready room can take a new guest.")
    hk.check_in(session, room, hk.now(), body.guest_name if body else None)
    session.commit()
    return rooms_out(session, [room])[0]


@router.post("/{number}/requests", response_model=GuestRequestOut, status_code=201)
def create_guest_request(number: str, body: NewGuestRequest, session: Session = Depends(get_session)):
    """A guest's message. It is saved first, then the AI turns it into tasks and notes,
    or marks it for a person to review."""
    room = hk.get_room(session, number)
    if room.status != RoomStatus.occupied:
        raise HTTPException(409, f"Room {number} has no guest at the moment, so it can't take requests.")
    request = GuestRequest(room_number=number, text=body.text)
    session.add(request)
    session.commit()  # the guest's words are safe before the AI is involved
    session.refresh(request)

    hk.interpret_request(session, request)
    session.commit()
    session.refresh(request)
    return request_out(session, request)
