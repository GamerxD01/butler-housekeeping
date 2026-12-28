from fastapi import APIRouter, Depends
from sqlmodel import Session

from app import housekeeping as hk
from app.db import get_session
from app.routes.rooms import rooms_out
from app.schemas import AssignTask, CompleteTask, RoomOut, TakeTask

router = APIRouter(prefix="/api/tasks", tags=["tasks"])


@router.patch("/{task_id}", response_model=RoomOut)
def assign_task(task_id: int, body: AssignTask, session: Session = Depends(get_session)):
    """Assign a cleaner (or clear the assignment). Returns the task's room, updated."""
    task = hk.get_task(session, task_id)
    hk.assign_task(session, task, body.assignee, hk.now())
    session.commit()
    return rooms_out(session, [hk.get_room(session, task.room_number)])[0]


@router.post("/{task_id}/take", response_model=RoomOut)
def take_task(task_id: int, body: TakeTask, session: Session = Depends(get_session)):
    """A cleaner takes work nobody has. Refused if someone else got there first."""
    task = hk.get_task(session, task_id)
    hk.take_task(session, task, body.cleaner, hk.now())
    session.commit()
    return rooms_out(session, [hk.get_room(session, task.room_number)])[0]


@router.post("/{task_id}/complete", response_model=RoomOut)
def complete_task(task_id: int, body: CompleteTask | None = None, session: Session = Depends(get_session)):
    """Mark a task done. Completing a cleaning task makes the room ready; if nobody was assigned, say who cleaned it
    (`by`). If that was the cleaner's last job, they are given the next one straight away (see hk.refill)."""
    task = hk.get_task(session, task_id)
    now = hk.now()
    body = body or CompleteTask()
    hk.complete_task(session, task, now, by=body.by, actor=body.actor)
    if task.assignee:
        hk.refill(session, task.assignee, now)
    session.commit()
    return rooms_out(session, [hk.get_room(session, task.room_number)])[0]
