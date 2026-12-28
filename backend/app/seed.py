"""Demo data: a 500-room hotel on 10 floors (101-150 ... 1001-1050).

A few "story" rooms are fixed so the demo and the tests can rely on them:
  101 occupied (Ana Silva)      103 dirty, nobody on it        204 dirty, Asha, guest arriving
  104 ready (cleaned by Joseph) 201 dirty, Ravi                203 ready, guest arriving
  302 dirty, URGENT: paid early check-in, ready in 1h 40m, Meena
  507 and 912 overdue, 604 at risk
The other ~490 rooms are generated with a fixed random seed, so every run looks the same.
All times are relative to when the seed runs, so the demo never goes stale: use "Reset demo".
Rooms with a guest arriving today get the booking's expected arrival as `ready_by`.

Run `python -m app.seed --reset` to wipe the database and start again.
"""

import random
import sys
from datetime import date, datetime, timedelta

from sqlmodel import Session, SQLModel, delete, select

from app.db import engine
from app.housekeeping import CLEANERS
from app.models import (
    Activity, BookingEvent, GuestRequest, Notice, OffDuty, Priority, RequestStatus, Room, RoomStatus, Task, TaskKind,
    TaskSource, TaskStatus, utcnow,
)

FLOORS = range(1, 11)
ROOMS_PER_FLOOR = 50
GUESTS = ["Ana Silva", "Rahul Mehta", "Li Wei", "Sara Khan", "Tom Becker", "Aisha Noor", "Marco Rossi",
          "Yuki Tanaka", "Priyanka Rao", "John Smith", "Elena Petrova", "Omar Haddad", "Grace Kim", "Lucas Brown"]
REQUESTS = [("Bring extra towels", "Can I have extra towels please?"),
            ("Bring 2 more pillows", "Two more pillows please"),
            ("Fix the bathroom light", "The bathroom light is not working"),
            ("Bring a hair dryer", "Do you have a hair dryer?"),
            ("Refill the coffee pods", "We ran out of coffee pods"),
            ("Bring a baby cot", "Could we get a cot for our baby?"),
            ("Replace the TV remote batteries", "TV remote isn't working"),
            ("Bring bottled water", "2 bottles of water please")]
TO_CHECK = ["the thing in the bathroom is doing it again", "can someone come at the usual time"]


def _room(number: int, status: RoomStatus, now: datetime, **extra) -> Room:
    return Room(number=str(number), floor=number // 100, status=status, **extra)


def _story_rooms(now: datetime, today: date) -> list[tuple[Room, str | None]]:
    """(room, cleaner on its cleaning task). The cleaner is only used for dirty rooms."""
    ago = lambda minutes: now - timedelta(minutes=minutes)  # noqa: E731
    return [
        (_room(101, RoomStatus.occupied, now, guest_name="Ana Silva", departs_on=today + timedelta(days=1)), None),
        (_room(102, RoomStatus.occupied, now, guest_name="Rahul Mehta", departs_on=today + timedelta(days=2)), None),
        (_room(103, RoomStatus.dirty, now, status_changed_at=ago(60)), None),
        (_room(104, RoomStatus.ready, now, cleaned_by="Joseph", status_changed_at=ago(20 * 60)), None),
        (_room(201, RoomStatus.dirty, now, status_changed_at=ago(90)), "Ravi"),
        (_room(202, RoomStatus.occupied, now, guest_name="Li Wei", departs_on=today), None),
        (_room(203, RoomStatus.ready, now, arriving_today=True, cleaned_by="Meena", status_changed_at=ago(4 * 60)), None),
        (_room(204, RoomStatus.dirty, now, arriving_today=True, status_changed_at=ago(70),
               ready_by=now + timedelta(minutes=70)), "Asha"),
        (_room(301, RoomStatus.occupied, now, guest_name="Sara Khan", departs_on=today + timedelta(days=3)), None),
        (_room(302, RoomStatus.dirty, now, status_changed_at=ago(40), priority=Priority.urgent,
               ready_by=now + timedelta(hours=1, minutes=40), priority_reason="Paid early check-in"), "Meena"),
        (_room(507, RoomStatus.dirty, now, status_changed_at=ago(150), priority=Priority.high,
               ready_by=ago(25), priority_reason="VIP arrival"), "Priya"),
        (_room(912, RoomStatus.dirty, now, status_changed_at=ago(100), priority=Priority.high,
               ready_by=ago(10), priority_reason="Paid early check-in"), None),
        (_room(604, RoomStatus.dirty, now, status_changed_at=ago(80), priority=Priority.high,
               ready_by=now + timedelta(minutes=30), priority_reason="Group arriving"), "Arjun"),
    ]


def seed(session: Session) -> None:
    if session.exec(select(Room)).first() is not None:
        return
    rng = random.Random(7)  # fixed: the same hotel every time
    now, today = utcnow(), date.today()
    floater = [name for name, floor in CLEANERS.items() if floor is None]
    home = {floor: name for name, floor in CLEANERS.items() if floor is not None}

    story = _story_rooms(now, today)
    taken = {room.number for room, _ in story}
    rooms: list[tuple[Room, str | None]] = list(story)
    for floor in FLOORS:
        for n in range(1, ROOMS_PER_FLOOR + 1):
            number = floor * 100 + n
            if str(number) in taken:
                continue
            roll = rng.random()
            if roll < 0.72:
                room = _room(number, RoomStatus.occupied, now, guest_name=rng.choice(GUESTS),
                             departs_on=today + timedelta(days=rng.randint(0, 4)))
                rooms.append((room, None))
            elif roll < 0.90:
                arriving = rng.random() < 0.2
                room = _room(number, RoomStatus.dirty, now, status_changed_at=now - timedelta(minutes=rng.randint(10, 140)),
                             arriving_today=arriving,
                             # the booking's expected arrival: when the room must be ready
                             ready_by=now + timedelta(minutes=rng.randint(60, 330)) if arriving else None)
                cleaner = None if rng.random() < 0.12 else (home[floor] if rng.random() < 0.8 else rng.choice(floater))
                rooms.append((room, cleaner))
            else:
                room = _room(number, RoomStatus.ready, now, status_changed_at=now - timedelta(minutes=rng.randint(30, 600)),
                             arriving_today=rng.random() < 0.3, cleaned_by=home[floor])
                rooms.append((room, None))

    session.add_all(room for room, _ in rooms)
    for room, cleaner in rooms:
        if room.status == RoomStatus.dirty:
            session.add(Task(room_number=room.number, kind=TaskKind.cleaning, title="Clean the room",
                             assignee=cleaner, created_at=room.status_changed_at))
    session.flush()

    # Open guest requests: AI-made tasks on occupied rooms (some already picked up), and two for staff to check.
    occupied = [room for room, _ in rooms if room.status == RoomStatus.occupied and room.number != "101"]
    for i, (room, (title, text)) in enumerate(zip(rng.sample(occupied, len(REQUESTS)), REQUESTS)):
        asked = now - timedelta(minutes=rng.randint(5, 50))
        request = GuestRequest(room_number=room.number, text=text, status=RequestStatus.processed, created_at=asked)
        session.add(request)
        session.flush()
        session.add(Task(room_number=room.number, kind=TaskKind.request, title=title, source=TaskSource.guest,
                         request_id=request.id, created_at=asked,
                         assignee=home[room.floor] if i % 2 else None))
    for room, text in zip(rng.sample(occupied, len(TO_CHECK)), TO_CHECK):
        session.add(GuestRequest(room_number=room.number, text=text, status=RequestStatus.needs_review,
                                 reason="Not clear what needs doing.", created_at=now - timedelta(minutes=15)))
    _history(session, rooms, now)
    session.commit()


def _history(session: Session, rooms: list[tuple[Room, str | None]], now: datetime) -> None:
    """Some of today's history, so rooms show what happened and the staff report has numbers.
    Its own random numbers, so the rooms above stay exactly the same."""
    rng = random.Random(11)
    cleaning = {t.room_number: t for t in session.exec(select(Task).where(Task.kind == TaskKind.cleaning))}
    for room, cleaner in rooms:
        if room.status == RoomStatus.dirty:
            out = room.status_changed_at
            session.add(Activity(at=out, room_number=room.number, action="checked_out", actor="Booking system"))
            if cleaner:
                session.add(Activity(at=out + timedelta(minutes=rng.randint(2, 8)), room_number=room.number,
                                     task_id=cleaning[room.number].id, action="assigned", actor="Manager", cleaner=cleaner))
        elif room.status == RoomStatus.ready and room.cleaned_by:
            done = room.status_changed_at
            took = timedelta(minutes=rng.randint(18, 55))
            task = Task(room_number=room.number, kind=TaskKind.cleaning, title="Clean the room", status=TaskStatus.done,
                        assignee=room.cleaned_by, created_at=done - took - timedelta(minutes=10), completed_at=done)
            session.add(task)
            session.flush()
            session.add_all([
                Activity(at=task.created_at, room_number=room.number, action="checked_out", actor="Booking system"),
                Activity(at=done - took, room_number=room.number, task_id=task.id, action="assigned", actor="Manager",
                         cleaner=room.cleaned_by),
                Activity(at=done, room_number=room.number, task_id=task.id, action="cleaned", actor=room.cleaned_by,
                         cleaner=room.cleaned_by),
            ])


def reset(session: Session) -> None:
    """Delete everything and seed again. Used by `--reset` and the manager's "Reset demo" button."""
    for table in (Activity, OffDuty, Notice, Task, GuestRequest, BookingEvent, Room):
        session.exec(delete(table))
    session.commit()
    seed(session)


if __name__ == "__main__":
    if "--reset" in sys.argv:
        SQLModel.metadata.drop_all(engine)  # also picks up new columns, since there are no migrations
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        seed(s)
    print("Seeded 500 rooms.")
