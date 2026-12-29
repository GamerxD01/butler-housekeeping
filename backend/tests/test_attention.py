"""The rules for a large hotel: what needs attention, in what order, and who should do it."""
from datetime import time, timedelta

import pytest
from fastapi import HTTPException

from app import housekeeping as hk
from app.models import Priority, Room, RoomStatus, Task, TaskKind, TaskStatus, utcnow


def make_room(number="999", status=RoomStatus.dirty, **extra) -> Room:
    return Room(number=number, floor=int(number) // 100, status=status, **extra)


def cleaning(assignee=None) -> Task:
    return Task(room_number="999", kind=TaskKind.cleaning, title="Clean the room", assignee=assignee)


# ---------- needs_attention ----------

def test_a_room_past_its_ready_by_time_is_overdue():
    now = utcnow()
    room = make_room(ready_by=now - timedelta(minutes=1), status_changed_at=now)

    assert "overdue" in hk.needs_attention(room, [cleaning("Asha")], False, now)


def test_a_room_close_to_its_deadline_is_at_risk_not_overdue():
    now = utcnow()
    room = make_room(ready_by=now + timedelta(minutes=30), status_changed_at=now)

    reasons = hk.needs_attention(room, [cleaning("Asha")], False, now)
    assert "at_risk" in reasons and "overdue" not in reasons


def test_a_ready_room_is_never_overdue():
    now = utcnow()
    room = make_room(status=RoomStatus.ready, ready_by=now - timedelta(hours=1), status_changed_at=now)

    assert hk.needs_attention(room, [], False, now) == []


def test_dirty_rooms_with_nobody_on_them_or_dirty_too_long_need_attention():
    now = utcnow()
    room = make_room(status_changed_at=now - timedelta(hours=3))

    reasons = hk.needs_attention(room, [cleaning(None)], False, now)
    assert {"unassigned", "dirty_too_long"} <= set(reasons)


def test_a_normal_dirty_room_someone_is_cleaning_needs_no_attention():
    now = utcnow()
    room = make_room(status_changed_at=now - timedelta(minutes=20))

    assert hk.needs_attention(room, [cleaning("Asha")], False, now) == []


def test_guest_requests_and_requests_to_check_need_attention():
    now = utcnow()
    room = make_room(status=RoomStatus.occupied, status_changed_at=now)
    towels = Task(room_number="999", kind=TaskKind.request, title="Bring towels")

    assert hk.needs_attention(room, [towels], True, now) == ["open_request", "request_to_check"]


def test_the_attention_list_puts_overdue_first_then_the_nearest_deadline(session):
    items = hk.attention_list(session, utcnow())
    numbers = [a.room.number for a in items]

    assert set(numbers[:2]) == {"507", "912"}  # the two overdue rooms in the demo data
    assert numbers[2] == "604"                  # at risk: 30 minutes left
    deadlines = [a.deadline for a in items[2:] if a.deadline]
    assert deadlines == sorted(deadlines)


def test_a_room_leaves_the_list_once_its_reason_is_resolved(client, session):
    task = next(t for t in hk.open_tasks(session, "103") if t.kind == TaskKind.cleaning)
    assert "103" in [a.room.number for a in hk.attention_list(session, utcnow())]  # dirty, nobody on it

    client.patch(f"/api/tasks/{task.id}", json={"assignee": "Asha"})
    session.expire_all()

    assert "103" not in [a.room.number for a in hk.attention_list(session, utcnow())]


# ---------- priority ----------

def test_marking_priority_sets_a_ready_by_time_today_at_the_hotel():
    now = utcnow().replace(hour=1, minute=0)  # 06:30 in India
    room = make_room(status_changed_at=now)

    hk.set_priority(room, Priority.urgent, time(12, 0), "Paid early check-in", now)

    assert room.priority == Priority.urgent
    assert room.ready_by.astimezone(hk.HOTEL_TZ).strftime("%H:%M") == "12:00"
    assert room.priority_reason == "Paid early check-in"


def test_a_ready_by_time_that_has_passed_is_refused():
    now = utcnow().replace(hour=10, minute=0)  # 15:30 in India
    with pytest.raises(HTTPException) as refused:
        hk.set_priority(make_room(status_changed_at=now), Priority.high, time(12, 0), None, now)
    assert refused.value.status_code == 422


def test_setting_priority_back_to_normal_clears_it():
    now = utcnow()
    room = make_room(priority=Priority.urgent, ready_by=now + timedelta(hours=1), priority_reason="VIP", status_changed_at=now)

    hk.set_priority(room, Priority.normal, None, None, now)

    assert (room.priority, room.ready_by, room.priority_reason) == (Priority.normal, None, None)


# ---------- queue and suggestion ----------

def test_a_priority_job_goes_to_the_top_of_a_busy_cleaners_queue(session):
    queue = hk.cleaner_queue(session, "Meena", utcnow())

    assert len(queue) > 3                     # Meena is busy
    assert queue[0][1].number == "302"         # the paid early check-in comes first
    assert all(room.priority == Priority.normal for _, room in queue[1:])


def test_queue_puts_the_earlier_ready_by_first_between_equal_priorities(session):
    now = utcnow()
    later, sooner = [room for _, room in hk.cleaner_queue(session, "Meena", now)][-2:]  # two normal jobs
    for room, minutes in ((later, 90), (sooner, 30)):
        hk.set_priority(room, Priority.high, None, None, now)
        room.ready_by = now + timedelta(minutes=minutes)
    session.commit()

    order = [room.number for _, room in hk.cleaner_queue(session, "Meena", now)]
    assert order[:3] == ["302", sooner.number, later.number]  # urgent, then high by ready-by


def test_suggestion_prefers_the_floors_own_cleaner_if_only_a_little_busier():
    room = make_room("912", status_changed_at=utcnow())
    load = {name: (1, False) for name in hk.CLEANERS}
    load["Divya"] = (4, False)  # 3 above the least busy: within MAX_GAP

    assert hk.suggest_cleaner(room, load) == "Divya"  # floor 9 is hers


def test_an_overloaded_floor_cleaner_is_passed_over_for_a_free_one():
    room = make_room("108", status_changed_at=utcnow())  # floor 1 is Asha's
    load = {name: (6, False) for name in hk.CLEANERS}
    load["Asha"], load["Ravi"] = (10, False), (2, False)

    assert hk.suggest_cleaner(room, load) == "Ravi"  # Asha is 8 above Ravi; Ravi is least busy


def test_among_equally_free_cleaners_the_nearest_floor_wins():
    room = make_room("108", status_changed_at=utcnow())
    load = {name: (2, False) for name in hk.CLEANERS}
    load["Asha"], load["Neha"], load["Imran"] = (10, False), (6, False), (6, False)  # floaters overloaded too

    assert hk.suggest_cleaner(room, load) == "Ravi"  # floor 2 is nearest to floor 1


def test_if_everyone_is_busy_the_floor_cleaner_still_wins():
    room = make_room("108", status_changed_at=utcnow())
    load = {name: (9, False) for name in hk.CLEANERS}
    load["Asha"] = (10, False)

    assert hk.suggest_cleaner(room, load) == "Asha"  # only 1 above the rest: not overloaded


def test_between_floaters_the_least_busy_one_is_suggested():
    room = make_room("1150", status_changed_at=utcnow())  # floor 11: nobody's home floor
    load = {name: (5, False) for name in hk.CLEANERS}
    load["Neha"], load["Imran"] = (4, False), (2, False)

    assert hk.suggest_cleaner(room, load) == "Imran"


def test_a_floater_on_a_priority_job_is_passed_over_for_a_free_one():
    room = make_room("1150", status_changed_at=utcnow())
    load = {name: (5, False) for name in hk.CLEANERS}
    load["Imran"], load["Neha"] = (1, True), (4, False)

    assert hk.suggest_cleaner(room, load) == "Neha"


def test_a_cleaner_sees_their_own_urgent_work_and_free_urgent_work_on_their_floor(session):
    items = hk.attention_for_cleaner(hk.attention_list(session, utcnow()), "Divya")
    numbers = [a.room.number for a in items]

    assert numbers[0] == "912"                         # floor 9, priority, nobody on it
    assert all(a.room.floor == 9 for a in items)


# ---------- bug fix: check-in on a dirty room ----------

def test_a_booking_check_in_on_a_dirty_room_closes_its_cleaning_task(client, session):
    event = {"event_id": "x9", "type": "checkin", "room": "103", "occurred_at": "2027-01-10T10:00:00Z"}

    assert client.post("/api/events", json=[event]).json()[0]["result"] == "applied"

    session.expire_all()
    assert session.get(Room, "103").status == RoomStatus.occupied
    assert [t for t in hk.open_tasks(session, "103") if t.kind == TaskKind.cleaning] == []
