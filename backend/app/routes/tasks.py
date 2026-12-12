from fastapi import APIRouter, Depends
from sqlmodel import Session

from app import housekeeping as hk
from app.db import get_session
from app.routes.rooms import rooms_out
from app.schemas import AssignTask, RoomOut, TakeTask

router = APIRouter(prefix="/api/tasks", tags=["tasks"])


@router.patch("/{task_id}", response_model=RoomOut)
def assign_task(task_id: int, body: AssignTask, session: Session = Depends(get_session)):
    """Assign a cleaner (or clear the assignment). Returns the task's room, updated."""
    task = hk.get_task(session, task_id)
    hk.assign_task(task, body.assignee)
    session.commit()
    return rooms_out(session, [hk.get_room(session, task.room_number)])[0]


@router.post("/{task_id}/take", response_model=RoomOut)
def take_task(task_id: int, body: TakeTask, session: Session = Depends(get_session)):
    """A cleaner takes work nobody has. Refused if someone else got there first."""
    task = hk.get_task(session, task_id)
    hk.take_task(task, body.cleaner)
    session.commit()
    return rooms_out(session, [hk.get_room(session, task.room_number)])[0]


@router.post("/{task_id}/complete", response_model=RoomOut)
def complete_task(task_id: int, session: Session = Depends(get_session)):
    """Mark a task done. Completing a cleaning task makes the room ready."""
    task = hk.get_task(session, task_id)
    hk.complete_task(session, task, hk.now())
    session.commit()
    return rooms_out(session, [hk.get_room(session, task.room_number)])[0]
