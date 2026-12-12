"""Ten made-up rooms for the demo, including 101, 102 and 103.

Run `python -m app.seed --reset` to wipe the database and start again.
"""

import sys
from datetime import date, timedelta

from sqlmodel import Session, SQLModel, select

from app.db import engine
from app.models import Room, RoomStatus, Task, TaskKind, utcnow


def seed(session: Session) -> None:
    if session.exec(select(Room)).first() is not None:
        return
    today = date.today()
    now = utcnow()
    hours_ago = lambda h: now - timedelta(hours=h)  # noqa: E731

    rooms = [
        Room(number="101", floor=1, status=RoomStatus.occupied, guest_name="Ana Silva", departs_on=today + timedelta(days=1)),
        Room(number="102", floor=1, status=RoomStatus.occupied, guest_name="Rahul Mehta", departs_on=today + timedelta(days=2)),
        Room(number="103", floor=1, status=RoomStatus.dirty, status_changed_at=hours_ago(1)),
        Room(number="104", floor=1, status=RoomStatus.ready, cleaned_by="Joseph", status_changed_at=hours_ago(20)),
        Room(number="201", floor=2, status=RoomStatus.dirty, status_changed_at=hours_ago(3)),
        Room(number="202", floor=2, status=RoomStatus.occupied, guest_name="Li Wei", departs_on=today),
        Room(number="203", floor=2, status=RoomStatus.ready, arriving_today=True, cleaned_by="Meena", status_changed_at=hours_ago(4)),
        Room(number="204", floor=2, status=RoomStatus.dirty, arriving_today=True, status_changed_at=hours_ago(2)),
        Room(number="301", floor=3, status=RoomStatus.occupied, guest_name="Sara Khan", departs_on=today + timedelta(days=3)),
        Room(number="302", floor=3, status=RoomStatus.occupied, guest_name="Tom Becker", departs_on=today + timedelta(days=1)),
    ]
    session.add_all(rooms)
    for room in rooms:
        if room.status == RoomStatus.dirty:
            assignee = {"201": "Ravi", "204": "Asha"}.get(room.number)
            session.add(Task(room_number=room.number, kind=TaskKind.cleaning, title="Clean the room",
                             assignee=assignee, created_at=room.status_changed_at))
    session.commit()


if __name__ == "__main__":
    if "--reset" in sys.argv:
        SQLModel.metadata.drop_all(engine)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        seed(s)
    print("Seeded 10 rooms.")
