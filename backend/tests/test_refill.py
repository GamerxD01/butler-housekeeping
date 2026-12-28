"""Nobody sits idle: a cleaner who runs out of work is given the next job, from any floor, and told about it."""

from sqlmodel import Session, select

from app import housekeeping as hk
from app.models import Priority, Task
from tests.small_hotel import NOW, dirty, notices, owner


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


def test_finishing_your_last_job_gives_you_the_next_one_and_a_notice(hotel, small_client):
    with Session(hotel) as session:
        dirty(session, "201", assignee="Ravi")
        dirty(session, "305", priority=Priority.high, due_in=-10)
        last_job = session.exec(select(Task).where(Task.room_number == "201")).one().id

    small_client.post(f"/api/tasks/{last_job}/complete")

    queue = small_client.get("/api/cleaners/Ravi/queue").json()
    assert [item["room"]["number"] for item in queue] == ["305"]
    shown = small_client.get("/api/cleaners/Ravi/notices").json()
    assert [n["text"] for n in shown] == ["Room 305 is yours now: overdue."]

    small_client.post(f"/api/notices/{shown[0]['id']}/seen")
    assert small_client.get("/api/cleaners/Ravi/notices").json() == []


def test_a_cleaner_with_an_empty_queue_can_ask_for_the_next_job(hotel, small_client):
    with Session(hotel) as session:
        dirty(session, "210")

    queue = small_client.post("/api/cleaners/Ravi/next").json()

    assert [item["room"]["number"] for item in queue] == ["210"]
    assert small_client.post("/api/cleaners/Ravi/next").json()[0]["room"]["number"] == "210"  # asking again changes nothing
    assert small_client.post("/api/cleaners/Nobody/next").status_code == 404
