from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from app import housekeeping as hk
from app.db import get_session
from app.models import GuestRequest, Room, RoomStatus, Task, TaskStatus
from app.schemas import CheckIn, GuestRequestOut, NewGuestRequest, RoomOut, TaskOut

router = APIRouter(prefix="/api/rooms", tags=["rooms"])


def task_out(task: Task, requests: dict[int, GuestRequest]) -> TaskOut:
    request = requests.get(task.request_id) if task.request_id else None
    return TaskOut(**task.model_dump(), guest_text=request.text if request else None)


def rooms_out(session: Session, rooms: list[Room]) -> list[RoomOut]:
    numbers = [room.number for room in rooms]
    tasks = list(session.exec(
        select(Task).where(Task.status == TaskStatus.open, Task.room_number.in_(numbers)).order_by(Task.created_at)
    ))
    request_ids = {task.request_id for task in tasks if task.request_id}
    requests = {r.id: r for r in session.exec(select(GuestRequest).where(GuestRequest.id.in_(request_ids)))}
    by_room: dict[str, list[TaskOut]] = {number: [] for number in numbers}
    for task in tasks:
        by_room[task.room_number].append(task_out(task, requests))
    return [RoomOut(**room.model_dump(), open_tasks=by_room[room.number]) for room in rooms]


def request_out(session: Session, request: GuestRequest) -> GuestRequestOut:
    tasks = [task_out(t, {request.id: request}) for t in hk.tasks_for_request(session, request.id)]
    return GuestRequestOut(**request.model_dump(), tasks=tasks)


@router.get("", response_model=list[RoomOut])
def list_rooms(session: Session = Depends(get_session)):
    """All rooms. Rooms with a guest arriving today come first, then by number."""
    rooms = list(session.exec(select(Room)))
    rooms.sort(key=lambda r: (not r.arriving_today, r.number))
    return rooms_out(session, rooms)


@router.get("/{number}", response_model=RoomOut)
def get_room(number: str, session: Session = Depends(get_session)):
    return rooms_out(session, [hk.get_room(session, number)])[0]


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
