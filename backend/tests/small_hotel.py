"""A small hotel built inside each test, so a test states exactly the rooms it is about."""

from datetime import timedelta

from sqlmodel import select

from app import housekeeping as hk
from app.models import Notice, Priority, Room, RoomStatus, Task, TaskKind

NOW = hk.now()


def dirty(session, number, assignee=None, priority=Priority.normal, due_in=None):
    """A dirty room with its cleaning task. `due_in` minutes from now sets a ready-by time (negative = overdue)."""
    ready_by = NOW + timedelta(minutes=due_in) if due_in is not None else None
    session.add(Room(number=number, floor=int(number) // 100, status=RoomStatus.dirty, status_changed_at=NOW,
                     priority=priority, ready_by=ready_by))
    session.add(Task(room_number=number, kind=TaskKind.cleaning, title="Clean the room", assignee=assignee,
                     created_at=NOW))
    session.commit()


def ready(session, number, cleaned_by=None):
    session.add(Room(number=number, floor=int(number) // 100, status=RoomStatus.ready, status_changed_at=NOW,
                     cleaned_by=cleaned_by))
    session.commit()


def cleaning(session, number):
    return session.exec(select(Task).where(Task.room_number == number, Task.kind == TaskKind.cleaning)
                        .order_by(Task.id.desc())).first()


def owner(session, number):
    return cleaning(session, number).assignee


def notices(session, name):
    return [n.text for n in session.exec(select(Notice).where(Notice.cleaner == name))]
