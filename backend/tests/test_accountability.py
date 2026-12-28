"""What happens when work is ignored, done badly or left behind, and the record of who did what."""

from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlmodel import Session

from app import housekeeping as hk
from app.models import Priority, Room, RoomStatus
from tests.small_hotel import NOW, cleaning, dirty, notices, owner, ready


# ---------- escalation ----------

def test_a_room_overdue_for_15_minutes_is_escalated(hotel):
    with Session(hotel) as session:
        dirty(session, "301", assignee="Meena", priority=Priority.high, due_in=-20)
        dirty(session, "302", assignee="Meena", priority=Priority.high, due_in=-5)

        reasons = {a.room.number: a.reasons for a in hk.attention_list(session, NOW)}

        assert "escalated" in reasons["301"]
        assert "overdue" in reasons["302"] and "escalated" not in reasons["302"]


def test_an_escalated_room_suggests_someone_other_than_the_cleaner_holding_it(small_client, hotel):
    with Session(hotel) as session:
        dirty(session, "301", assignee="Meena", priority=Priority.high, due_in=-20)

    room = small_client.get("/api/rooms/301").json()

    assert room["suggested_cleaner"] not in (None, "Meena")


def test_after_30_minutes_overdue_a_free_cleaner_takes_even_the_holders_only_job(hotel):
    with Session(hotel) as session:
        dirty(session, "301", assignee="Meena", priority=Priority.high, due_in=-35)

        task = hk.refill(session, "Ravi", NOW)

        assert task.room_number == "301" and owner(session, "301") == "Ravi"


# ---------- who cleaned it ----------

def test_a_room_cannot_be_marked_cleaned_without_saying_who_cleaned_it(small_client, hotel):
    with Session(hotel) as session:
        dirty(session, "103")
        task_id = cleaning(session, "103").id

    refused = small_client.post(f"/api/tasks/{task_id}/complete")
    assert refused.status_code == 409 and "Choose who cleaned room 103" in refused.json()["detail"]

    room = small_client.post(f"/api/tasks/{task_id}/complete", json={"by": "Asha", "actor": "Manager"}).json()
    assert room["status"] == "ready" and room["cleaned_by"] == "Asha"


# ---------- send back to cleaning ----------

def test_a_room_that_fails_inspection_goes_back_to_whoever_cleaned_it(small_client, hotel):
    with Session(hotel) as session:
        ready(session, "304", cleaned_by="Meena")

    room = small_client.post("/api/rooms/304/send-back", json={"reason": "bathroom"}).json()

    assert room["status"] == "dirty"
    assert [(t["title"], t["assignee"]) for t in room["open_tasks"]] == [("Clean again: bathroom", "Meena")]
    with Session(hotel) as session:
        assert notices(session, "Meena") == ["Room 304 needs another look: bathroom."]


def test_only_a_ready_room_can_be_sent_back(small_client, hotel):
    with Session(hotel) as session:
        dirty(session, "305")

    response = small_client.post("/api/rooms/305/send-back")

    assert response.status_code == 409 and "Only a ready room" in response.json()["detail"]


# ---------- gone for the day ----------

def test_a_cleaner_sent_home_releases_their_jobs_and_gets_no_new_work(small_client, hotel):
    with Session(hotel) as session:
        dirty(session, "301", assignee="Meena")
        dirty(session, "302", assignee="Meena")

    assert small_client.post("/api/cleaners/Meena/off-shift").json() == {"released": 2}

    with Session(hotel) as session:
        assert owner(session, "301") is None and owner(session, "302") is None
        assert hk.refill(session, "Meena", NOW) is None
        with pytest.raises(HTTPException) as refused:
            hk.assign_task(session, cleaning(session, "301"), "Meena", NOW)
        assert refused.value.status_code == 409
    assert small_client.get("/api/rooms/301").json()["suggested_cleaner"] != "Meena"
    cleaners = {c["name"]: c for c in small_client.get("/api/cleaners").json()}
    assert cleaners["Meena"]["on_duty"] is False

    small_client.post("/api/cleaners/Meena/on-shift")
    assert {c["name"]: c for c in small_client.get("/api/cleaners").json()}["Meena"]["on_duty"] is True


def test_being_sent_home_lasts_only_for_the_day(hotel):
    with Session(hotel) as session:
        hk.send_home(session, "Meena", NOW - timedelta(days=1))
        session.commit()

        assert "Meena" not in hk.off_duty(session, NOW)


# ---------- history and the staff report ----------

def test_a_room_keeps_a_history_of_who_did_what(small_client, hotel):
    with Session(hotel) as session:
        dirty(session, "201")
        task_id = cleaning(session, "201").id

    small_client.patch(f"/api/tasks/{task_id}", json={"assignee": "Ravi"})
    small_client.post(f"/api/tasks/{task_id}/complete", json={"actor": "Ravi"})

    history = small_client.get("/api/rooms/201/history").json()
    assert [(h["action"], h["actor"], h["cleaner"]) for h in history] == [
        ("cleaned", "Ravi", "Ravi"), ("assigned", "Manager", "Ravi")]


def test_the_staff_report_counts_jobs_done_minutes_taken_and_late_rooms(hotel):
    with Session(hotel) as session:
        dirty(session, "201", priority=Priority.high, due_in=20)
        task = cleaning(session, "201")
        hk.assign_task(session, task, "Ravi", NOW)
        hk.complete_task(session, task, NOW + timedelta(minutes=30))  # 10 minutes after its ready-by time
        session.commit()

        ravi = next(r for r in hk.staff_today(session, NOW + timedelta(minutes=31)) if r["name"] == "Ravi")

        assert (ravi["done"], ravi["avg_minutes"], ravi["late"]) == (1, 30, 1)
        assert [a.note for a in hk.history(session, "201") if a.action == "cleaned"] == ["10 min late"]


def test_booking_system_changes_are_in_the_history_too(hotel):
    with Session(hotel) as session:
        ready(session, "401")
        hk.apply_booking_event(session, "e1", "checkin", "401", NOW)
        session.commit()

        assert [(a.action, a.actor) for a in hk.history(session, "401")] == [("checked_in", "Booking system")]
        assert session.get(Room, "401").status == RoomStatus.occupied
