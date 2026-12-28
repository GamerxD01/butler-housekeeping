"""Nobody sits idle: a cleaner who runs out of work is given the next job, from any floor, and told about it."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

from app import housekeeping as hk
from app.db import get_session
from app.main import app
from app.models import Notice, Priority, Room, RoomStatus, Task, TaskKind

NOW = hk.now()


@pytest.fixture
def hotel():
    """A small hotel with no rooms yet; each test adds the rooms it needs."""
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    return engine


def dirty(session, number, assignee=None, priority=Priority.normal, due_in=None):
    """A dirty room with its cleaning task. `due_in` minutes from now sets a ready-by time (negative = overdue)."""
    ready_by = NOW + timedelta(minutes=due_in) if due_in is not None else None
    session.add(Room(number=number, floor=int(number) // 100, status=RoomStatus.dirty, status_changed_at=NOW,
                     priority=priority, ready_by=ready_by))
    session.add(Task(room_number=number, kind=TaskKind.cleaning, title="Clean the room", assignee=assignee,
                     created_at=NOW))
    session.commit()


def owner(session, number):
    return session.exec(select(Task).where(Task.room_number == number)).one().assignee


def notices(session, name):
    return [n.text for n in session.exec(select(Notice).where(Notice.cleaner == name))]


def test_a_free_cleaner_gets_urgent_work_nobody_has_on_the_nearest_floor(hotel):
    with Session(hotel) as session:
        dirty(session, "905", priority=Priority.high, due_in=-10)
        dirty(session, "305", priority=Priority.high, due_in=-10)

        task = hk.refill(session, "Ravi", NOW)  # floor 2
        session.commit()

        assert task.room_number == "305"
        assert owner(session, "305") == "Ravi"
        assert notices(session, "Ravi") == ["Room 305 is yours now: overdue."]


def test_overdue_beats_nearer_work_that_is_only_at_risk(hotel):
    with Session(hotel) as session:
        dirty(session, "205", priority=Priority.high, due_in=20)   # at risk, Ravi's own floor
        dirty(session, "905", priority=Priority.high, due_in=-10)  # overdue, far away

        assert hk.refill(session, "Ravi", NOW).room_number == "905"


def test_urgent_work_moves_from_a_busy_colleague_but_never_their_first_job(hotel):
    with Session(hotel) as session:
        dirty(session, "302", assignee="Meena", priority=Priority.urgent, due_in=20)  # first in her queue
        dirty(session, "301", assignee="Meena", priority=Priority.high, due_in=-10)   # overdue, waiting behind it
        dirty(session, "303", assignee="Meena")

        task = hk.refill(session, "Ravi", NOW)
        session.commit()

        assert task.room_number == "301"
        assert owner(session, "302") == "Meena"
        assert notices(session, "Ravi") == ["Room 301 is yours now, moved from Meena: overdue."]
        assert notices(session, "Meena") == ["Room 301 moved to Ravi so it gets done in time."]


def test_a_colleague_keeps_the_one_job_they_are_on(hotel):
    with Session(hotel) as session:
        dirty(session, "301", assignee="Meena", priority=Priority.high, due_in=-10)

        assert hk.refill(session, "Ravi", NOW) is None
        assert owner(session, "301") == "Meena"


def test_with_nothing_urgent_a_free_cleaner_gets_any_waiting_room_nearest_first(hotel):
    with Session(hotel) as session:
        dirty(session, "703")
        dirty(session, "210")

        task = hk.refill(session, "Ravi", NOW)

        assert task.room_number == "210"


def test_nothing_changes_while_the_cleaner_still_has_work(hotel):
    with Session(hotel) as session:
        dirty(session, "201", assignee="Ravi")
        dirty(session, "305", priority=Priority.high, due_in=-10)

        assert hk.refill(session, "Ravi", NOW) is None
        assert owner(session, "305") is None


@pytest.fixture
def client(hotel):
    def session_override():
        with Session(hotel) as session:
            yield session

    app.dependency_overrides[get_session] = session_override
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_finishing_your_last_job_gives_you_the_next_one_and_a_notice(hotel, client):
    with Session(hotel) as session:
        dirty(session, "201", assignee="Ravi")
        dirty(session, "305", priority=Priority.high, due_in=-10)
        last_job = session.exec(select(Task).where(Task.room_number == "201")).one().id

    client.post(f"/api/tasks/{last_job}/complete")

    queue = client.get("/api/cleaners/Ravi/queue").json()
    assert [item["room"]["number"] for item in queue] == ["305"]
    shown = client.get("/api/cleaners/Ravi/notices").json()
    assert [n["text"] for n in shown] == ["Room 305 is yours now: overdue."]

    client.post(f"/api/notices/{shown[0]['id']}/seen")
    assert client.get("/api/cleaners/Ravi/notices").json() == []


def test_a_cleaner_with_an_empty_queue_can_ask_for_the_next_job(hotel, client):
    with Session(hotel) as session:
        dirty(session, "210")

    queue = client.post("/api/cleaners/Ravi/next").json()

    assert [item["room"]["number"] for item in queue] == ["210"]
    assert client.post("/api/cleaners/Ravi/next").json()[0]["room"]["number"] == "210"  # asking again changes nothing
    assert client.post("/api/cleaners/Nobody/next").status_code == 404
