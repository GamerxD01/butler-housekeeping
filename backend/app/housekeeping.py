"""The housekeeping rules. Routes call these; nothing here knows about HTTP requests.

    occupied --check out--> dirty (+ cleaning task) --task completed--> ready --check in--> occupied

At 500+ rooms nobody can scroll to find what matters, so this file also decides:
  needs_attention()  why a room needs action now (one rule for managers and cleaners)
  urgency()          the order that list is shown in
  cleaner_queue()    a cleaner's jobs: priority first, then ready-by, then oldest
  suggest_cleaner()  who should take a room: nobody overloaded, then same floor, then the least busy
  refill()           a cleaner who runs out of work gets the next job, from any floor, and is told
  log()              every action is written to the Activity table: a room's history and the staff report
"""

import os
import re
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import func, or_
from sqlmodel import Session, select

from app import ai
from app.models import (
    Activity,
    BookingEvent,
    GuestRequest,
    Notice,
    OffDuty,
    Priority,
    RequestStatus,
    Room,
    RoomStatus,
    Task,
    TaskKind,
    TaskSource,
    TaskStatus,
    utcnow,
)

# Each cleaner's home floor; None = a floater who covers any floor.
# Used to suggest who should take a room (same floor first) and what a cleaner can pick up.
CLEANERS: dict[str, int | None] = {
    "Asha": 1, "Ravi": 2, "Meena": 3, "Joseph": 4, "Priya": 5,
    "Arjun": 6, "Fatima": 7, "Karan": 8, "Divya": 9, "Sunil": 10,
    "Neha": None, "Imran": None,
}

HOTEL_TZ = ZoneInfo(os.getenv("HOTEL_TZ", "Asia/Kolkata"))  # "ready by 12:00" means 12:00 at the hotel
CHECK_IN_TIME = time(14, 0)          # a guest arriving today expects the room by then
DIRTY_TOO_LONG = timedelta(hours=2)  # a dirty room nobody has finished after this long
AT_RISK = timedelta(minutes=45)      # less than this left before a deadline
ESCALATE_AFTER = timedelta(minutes=15)   # overdue this long: top of the manager's list, offered to someone else
AUTO_ASSIGN = os.getenv("AUTO_ASSIGN", "1") != "0"  # checkout gives the job to someone at once
MAX_GAP = 3  # a cleaner this many jobs above the least busy one gets no new rooms (fairness)
TAKE_BACK_AFTER = timedelta(minutes=30)  # overdue this long: a free cleaner may take it even from the one holding it
PRIORITY_RANK = {Priority.urgent: 0, Priority.high: 1, Priority.normal: 2}
URGENT = {"overdue", "at_risk", "priority", "arriving_not_ready"}
NEVER = datetime.max.replace(tzinfo=timezone.utc)  # sorts rooms without a deadline last


# ---------- lookups ----------

def get_room(session: Session, number: str) -> Room:
    room = session.get(Room, number)
    if room is None:
        raise HTTPException(404, f"Room {number} doesn't exist.")
    return room


def get_task(session: Session, task_id: int) -> Task:
    task = session.get(Task, task_id)
    if task is None:
        raise HTTPException(404, f"Task {task_id} doesn't exist.")
    return task


def get_request(session: Session, request_id: int) -> GuestRequest:
    request = session.get(GuestRequest, request_id)
    if request is None:
        raise HTTPException(404, f"Guest request {request_id} doesn't exist.")
    return request


def log(session: Session, room_number: str, action: str, at: datetime, *, actor: str | None = None,
        cleaner: str | None = None, note: str | None = None, task: Task | None = None) -> None:
    """One line of history. `actor` did it; `cleaner` is who it concerns."""
    session.add(Activity(at=at, room_number=room_number, task_id=task.id if task else None, action=action,
                         actor=actor, cleaner=cleaner, note=note))


def open_tasks(session: Session, room_number: str, kind: TaskKind | None = None) -> list[Task]:
    query = select(Task).where(Task.room_number == room_number, Task.status == TaskStatus.open)
    if kind is not None:
        query = query.where(Task.kind == kind)
    return list(session.exec(query))


# ---------- room changes ----------

def _set_status(room: Room, status: RoomStatus, at: datetime) -> None:
    room.status = status
    room.status_changed_at = at
    room.last_event_at = at


def check_out(session: Session, room: Room, at: datetime, actor: str = "Manager") -> None:
    """The guest leaves: the room needs cleaning, and the guest's open requests and notes no longer apply."""
    for task in open_tasks(session, room.number):
        if task.kind in (TaskKind.request, TaskKind.note):
            task.status = TaskStatus.done
            task.completed_at = at
    new_task = None
    if not open_tasks(session, room.number, TaskKind.cleaning):
        new_task = Task(room_number=room.number, kind=TaskKind.cleaning, title="Clean the room", created_at=at)
        session.add(new_task)
    _set_status(room, RoomStatus.dirty, at)
    room.guest_name = None
    room.departs_on = None
    room.cleaned_by = None
    log(session, room.number, "checked_out", at, actor=actor)
    if new_task is not None and AUTO_ASSIGN:
        auto_assign(session, room, new_task, at)


def auto_assign(session: Session, room: Room, task: Task, at: datetime) -> str | None:
    """Give a new cleaning job straight to the fairest cleaner (suggest_cleaner), no manager needed.
    Off-duty cleaners are skipped. The cleaner gets a notice; the Activity log says it was automatic."""
    session.flush()
    who = suggest_cleaner(room, workload(session), off_duty(session, at))
    if who is None:
        return None  # everyone is off duty: it stays in "Nobody on it" for the manager
    task.assignee = who
    log(session, room.number, "assigned", at, actor="Auto-assign", cleaner=who, task=task)
    session.add(Notice(cleaner=who, text=f"Room {room.number} is yours now: it was just checked out.", created_at=at))
    return who


def check_in(session: Session, room: Room, at: datetime, guest_name: str | None = None, actor: str = "Manager") -> None:
    # The booking system is the source of truth: if it says a guest is in, they are in.
    # A cleaning task left open from before no longer applies; the next check-out creates a new one.
    for task in open_tasks(session, room.number, TaskKind.cleaning):
        task.status = TaskStatus.done
        task.completed_at = at
    _set_status(room, RoomStatus.occupied, at)
    room.guest_name = guest_name
    room.arriving_today = False
    clear_priority(room)  # the promise was for this arrival
    log(session, room.number, "checked_in", at, actor=actor, note=guest_name)


def complete_task(session: Session, task: Task, at: datetime, by: str | None = None, actor: str | None = None) -> None:
    """Mark a task done. A cleaning task always records who cleaned the room: its cleaner, or `by`."""
    if task.status == TaskStatus.done:
        raise HTTPException(409, "This task is already done.")
    if by is not None and by not in CLEANERS:
        raise HTTPException(422, f"{by} is not on the cleaner list.")
    if task.assignee is None and by is not None:
        task.assignee = by
    room = get_room(session, task.room_number)
    if task.kind == TaskKind.cleaning and task.assignee is None:
        raise HTTPException(409, f"Choose who cleaned room {room.number} first.")
    due = deadline(room, at)
    late = f"{int((at - due).total_seconds() // 60)} min late" if due is not None and at > due else None
    task.status = TaskStatus.done
    task.completed_at = at
    if task.kind == TaskKind.cleaning and room.status == RoomStatus.dirty:
        _set_status(room, RoomStatus.ready, at)
        room.cleaned_by = task.assignee
    log(session, room.number, "cleaned" if task.kind == TaskKind.cleaning else "done", at,
        actor=actor or task.assignee, cleaner=task.assignee, note=late if task.kind == TaskKind.cleaning else task.title,
        task=task)


def _check_can_work(session: Session, task: Task, name: str, at: datetime) -> None:
    if name not in CLEANERS:
        raise HTTPException(422, f"{name} is not on the cleaner list. Choose one of: {', '.join(CLEANERS)}.")
    if task.status == TaskStatus.done:
        raise HTTPException(409, "This task is already done, so it can't be reassigned.")
    if name in off_duty(session, at):
        raise HTTPException(409, f"{name} is marked as gone for the day.")


def assign_task(session: Session, task: Task, assignee: str | None, at: datetime, actor: str = "Manager") -> None:
    """The manager gives work to someone, moves it, or clears it."""
    if assignee is not None:
        _check_can_work(session, task, assignee, at)
    elif task.status == TaskStatus.done:
        raise HTTPException(409, "This task is already done, so it can't be reassigned.")
    previous = task.assignee
    if previous == assignee:
        return
    task.assignee = assignee
    if assignee is None:
        log(session, task.room_number, "unassigned", at, actor=actor, cleaner=previous, task=task)
    else:
        log(session, task.room_number, "assigned", at, actor=actor, cleaner=assignee,
            note=f"from {previous}" if previous else None, task=task)


def take_task(session: Session, task: Task, cleaner: str, at: datetime) -> None:
    """A cleaner picks up unassigned work. Unlike assign_task, it never takes work from someone else."""
    if task.assignee is not None and task.assignee != cleaner:
        raise HTTPException(409, f"{task.assignee} already took this. Pick another room.")
    _check_can_work(session, task, cleaner, at)
    if task.assignee == cleaner:
        return
    task.assignee = cleaner
    log(session, task.room_number, "taken", at, actor=cleaner, cleaner=cleaner, task=task)


def send_back(session: Session, room: Room, reason: str | None, at: datetime, actor: str = "Manager") -> Task:
    """A ready room failed inspection: it is dirty again, and whoever cleaned it is asked to go back."""
    if room.status != RoomStatus.ready:
        raise HTTPException(409, f"Room {room.number} is {room.status.value}. Only a ready room can be sent back.")
    reason = (reason or "").strip() or None
    who = room.cleaned_by if room.cleaned_by in CLEANERS and room.cleaned_by not in off_duty(session, at) else None
    task = Task(room_number=room.number, kind=TaskKind.cleaning, title=f"Clean again: {reason}" if reason else "Clean again",
                assignee=who, source=TaskSource.staff, created_at=at)
    session.add(task)
    session.flush()
    _set_status(room, RoomStatus.dirty, at)
    room.cleaned_by = None
    log(session, room.number, "sent_back", at, actor=actor, cleaner=who, note=reason, task=task)
    if who:
        session.add(Notice(cleaner=who, text=f"Room {room.number} needs another look" + (f": {reason}." if reason else "."),
                           created_at=at))
    return task


# ---------- who is on shift ----------

def off_duty(session: Session, now: datetime) -> set[str]:
    """Cleaners sent home today. Tomorrow they are back on shift by themselves."""
    start = hotel_today_at(time(0, 0), now)
    return {row.name for row in session.exec(select(OffDuty)) if to_utc(row.since) >= start}


def send_home(session: Session, name: str, at: datetime, actor: str = "Manager") -> int:
    """A cleaner goes home (sick, end of shift): their open jobs go back to the pool. Returns how many."""
    get_cleaner_floor(name)
    row = session.get(OffDuty, name)
    if row is None:
        session.add(OffDuty(name=name, since=at))
    else:
        row.since = at
    jobs = session.exec(select(Task).where(Task.assignee == name, Task.status == TaskStatus.open,
                                           Task.kind != TaskKind.note)).all()
    for task in jobs:
        task.assignee = None
        log(session, task.room_number, "released", at, actor=actor, cleaner=name, task=task)
    return len(jobs)


def back_on_shift(session: Session, name: str) -> None:
    get_cleaner_floor(name)
    row = session.get(OffDuty, name)
    if row is not None:
        session.delete(row)


# ---------- priority rooms ----------

def hotel_today_at(clock: time, now: datetime) -> datetime:
    """Today's date at the hotel, at the given local time, as UTC."""
    local_day = now.astimezone(HOTEL_TZ).date()
    return datetime.combine(local_day, clock, HOTEL_TZ).astimezone(timezone.utc)


def set_priority(room: Room, level: Priority, ready_by: time | None, reason: str | None, now: datetime) -> None:
    if level == Priority.normal:
        clear_priority(room)
        return
    deadline = None
    if ready_by is not None:
        deadline = hotel_today_at(ready_by, now)
        if deadline <= now:
            raise HTTPException(422, f"{ready_by:%H:%M} has already passed today. Pick a later time.")
    room.priority = level
    room.ready_by = deadline
    room.priority_reason = (reason or "").strip() or None


def priority_text(room: Room) -> str:
    """e.g. "Urgent: Paid early check-in, ready by 12:00", for the room's history."""
    text = room.priority.value.capitalize()
    if room.priority_reason:
        text += f": {room.priority_reason}"
    if room.ready_by:
        text += f", ready by {to_utc(room.ready_by).astimezone(HOTEL_TZ):%H:%M}"
    return text


def clear_priority(room: Room) -> None:
    room.priority = Priority.normal
    room.ready_by = None
    room.priority_reason = None


# ---------- what needs attention ----------

def deadline(room: Room, now: datetime) -> datetime | None:
    """When the room must be ready: its ready-by time, else check-in time for a guest arriving today."""
    if room.status == RoomStatus.ready:
        return None
    if room.ready_by is not None:
        return to_utc(room.ready_by)
    if room.arriving_today:
        return hotel_today_at(CHECK_IN_TIME, now)
    return None


def needs_attention(room: Room, tasks: list[Task], to_check: bool, now: datetime) -> list[str]:
    """Why this room needs someone to act now. An empty list means it doesn't.
    `tasks` are the room's open tasks; `to_check` = a guest request is waiting for staff."""
    reasons = []
    due = deadline(room, now)
    if due is not None:
        if now >= due:
            reasons.append("overdue")
            if now - due >= ESCALATE_AFTER:
                reasons.append("escalated")  # ignored too long: top of the manager's list
        elif due - now <= AT_RISK:
            reasons.append("at_risk")
    not_ready = room.status != RoomStatus.ready
    if room.priority != Priority.normal and not_ready:
        reasons.append("priority")
    if room.arriving_today and not_ready:
        reasons.append("arriving_not_ready")
    if room.status == RoomStatus.dirty:
        cleaning = [t for t in tasks if t.kind == TaskKind.cleaning]
        if not cleaning or any(t.assignee is None for t in cleaning):
            reasons.append("unassigned")
        if now - to_utc(room.status_changed_at) > DIRTY_TOO_LONG:
            reasons.append("dirty_too_long")
    if any(t.kind == TaskKind.request for t in tasks):
        reasons.append("open_request")
    if to_check:
        reasons.append("request_to_check")
    return reasons


def urgency(room: Room, reasons: list[str], now: datetime) -> tuple:
    """Sort key, most urgent first: overdue, then nearest deadline, then priority, then waiting longest."""
    return ("overdue" not in reasons, deadline(room, now) or NEVER, PRIORITY_RANK[room.priority],
            to_utc(room.status_changed_at), room.number)


@dataclass
class Attention:
    room: Room
    reasons: list[str]
    tasks: list[Task]  # the room's open tasks
    deadline: datetime | None


def open_tasks_by_room(session: Session, numbers: list[str]) -> dict[str, list[Task]]:
    by_room: dict[str, list[Task]] = {number: [] for number in numbers}
    if numbers:
        query = select(Task).where(Task.status == TaskStatus.open, Task.room_number.in_(numbers)).order_by(Task.created_at)
        for task in session.exec(query):
            by_room[task.room_number].append(task)
    return by_room


def rooms_to_check(session: Session) -> set[str]:
    query = select(GuestRequest.room_number).where(GuestRequest.status == RequestStatus.needs_review)
    return set(session.exec(query))


def attention_list(session: Session, now: datetime, floor: int | None = None) -> list[Attention]:
    """Every room that needs action, most urgent first.
    Only rooms that could need attention are loaded (dirty, priority, arriving, open requests), not all rooms."""
    to_check = rooms_to_check(session)
    with_requests = select(Task.room_number).where(Task.status == TaskStatus.open, Task.kind == TaskKind.request)
    query = select(Room).where(or_(
        Room.status == RoomStatus.dirty, Room.priority != Priority.normal, Room.arriving_today.is_(True),
        Room.number.in_(with_requests), Room.number.in_(to_check)))
    if floor is not None:
        query = query.where(Room.floor == floor)
    rooms = list(session.exec(query))
    tasks = open_tasks_by_room(session, [room.number for room in rooms])
    items = []
    for room in rooms:
        reasons = needs_attention(room, tasks[room.number], room.number in to_check, now)
        if reasons:
            items.append(Attention(room, reasons, tasks[room.number], deadline(room, now)))
    items.sort(key=lambda a: urgency(a.room, a.reasons, now))
    return items


def get_cleaner_floor(name: str) -> int | None:
    if name not in CLEANERS:
        raise HTTPException(404, f"{name} is not on the cleaner list.")
    return CLEANERS[name]


def attention_for_cleaner(items: list[Attention], name: str) -> list[Attention]:
    """A cleaner sees their own urgent work, plus urgent work nobody has on their floor (floaters: any floor).
    Sorted priority first, then deadline."""
    home = get_cleaner_floor(name)
    work = lambda a: [t for t in a.tasks if t.kind != TaskKind.note]  # noqa: E731

    def mine(a: Attention) -> bool:
        return any(t.assignee == name for t in work(a))

    def can_take(a: Attention) -> bool:
        on_my_floor = home is None or a.room.floor == home
        urgent_free = any(t.assignee is None and (t.kind == TaskKind.request or URGENT & set(a.reasons)) for t in work(a))
        return on_my_floor and urgent_free

    chosen = [a for a in items if mine(a) or can_take(a)]
    return sorted(chosen, key=lambda a: (PRIORITY_RANK[a.room.priority], a.deadline or NEVER, a.room.number))


# ---------- who does what ----------

def workload(session: Session) -> dict[str, tuple[int, bool]]:
    """For each cleaner: (open jobs, holds an urgent or high-priority cleaning job)."""
    open_work = (Task.status == TaskStatus.open, Task.kind != TaskKind.note, Task.assignee.is_not(None))
    counts = dict(session.exec(select(Task.assignee, func.count()).where(*open_work).group_by(Task.assignee)).all())
    urgent = set(session.exec(select(Task.assignee).join(Room, Room.number == Task.room_number)
                              .where(*open_work, Room.priority != Priority.normal)))
    return {name: (counts.get(name, 0), name in urgent) for name in CLEANERS}


def suggest_cleaner(room: Room, load: dict[str, tuple[int, bool]], skip: set[str] = frozenset()) -> str | None:
    """Fair first, then near. A cleaner with more than MAX_GAP jobs above the least busy one is
    overloaded and only gets the room if everyone is. Among the rest: the floor's own cleaner, then a
    floater, then the nearest floor; someone not on a priority job; then the fewest open jobs.
    `skip`: off duty, or the current holder."""
    choices = [name for name in CLEANERS if name not in skip]
    if not choices:
        return None
    min_jobs = min(load[name][0] for name in choices)

    def key(name: str):
        home = CLEANERS[name]
        jobs, has_urgent = load[name]
        overloaded = jobs > min_jobs + MAX_GAP
        group = 0 if home == room.floor else 1 if home is None else 2
        distance = 0 if home is None else abs(home - room.floor)
        return (overloaded, group, has_urgent, distance, jobs, name)
    return min(choices, key=key)


def cleaner_queue(session: Session, name: str, now: datetime) -> list[tuple[Task, Room]]:
    """A cleaner's open jobs in the order to do them: priority first, then ready-by, then oldest.
    Cleaners are never idle, so a priority job jumps to the top instead of waiting for a gap."""
    get_cleaner_floor(name)
    query = (select(Task, Room).join(Room, Room.number == Task.room_number)
             .where(Task.assignee == name, Task.status == TaskStatus.open, Task.kind != TaskKind.note))
    rows = list(session.exec(query))
    return sorted(rows, key=lambda row: (PRIORITY_RANK[row[1].priority], deadline(row[1], now) or NEVER,
                                         to_utc(row[0].created_at)))


# ---------- keeping everyone busy ----------

# What a notice says about why a room was given to someone.
WHY = {"overdue": "overdue", "escalated": "overdue for over 15 minutes", "at_risk": "under 45 minutes left", "priority": "a priority room",
       "arriving_not_ready": "a guest is arriving", "unassigned": "nobody had it",
       "dirty_too_long": "dirty for over 2 hours", "open_request": "a guest is waiting"}


def find_next_job(session: Session, name: str, now: datetime) -> tuple[Task, str | None, Attention] | None:
    """The job a cleaner with nothing left should do next, and who it moves from (None = nobody had it).

    1. Urgent work nobody has: overdue first, then the nearest floor.
    2. Else urgent work a busy colleague hasn't reached: not their first job, which they may be doing now,
       unless it is 30+ minutes overdue (TAKE_BACK_AFTER).
    3. Else any work nobody has, nearest floor first.
    """
    home = get_cleaner_floor(name)
    items = attention_list(session, now)  # most urgent first
    rank = {a.room.number: i for i, a in enumerate(items)}
    near = lambda a: 0 if home is None else abs(a.room.floor - home)  # noqa: E731
    urgent = lambda a: bool(URGENT & set(a.reasons))  # noqa: E731
    work = [(t, a) for a in items for t in a.tasks if t.kind != TaskKind.note]
    free = [(t, a) for t, a in work if t.assignee is None]

    urgent_free = [(t, a) for t, a in free if urgent(a)]
    if urgent_free:
        task, a = min(urgent_free, key=lambda p: ("overdue" not in p[1].reasons, near(p[1]), rank[p[1].room.number]))
        return task, None, a

    first_job: dict[str, int | None] = {}
    for task, a in work:
        owner = task.assignee
        if owner is None or owner == name or owner not in CLEANERS or not urgent(a):
            continue
        if owner not in first_job:
            queue = cleaner_queue(session, owner, now)
            first_job[owner] = queue[0][0].id if queue else None
        held_too_long = a.deadline is not None and now - a.deadline >= TAKE_BACK_AFTER
        if task.id != first_job[owner] or held_too_long:
            return task, owner, a

    if free:
        task, a = min(free, key=lambda p: (near(p[1]), rank[p[1].room.number]))
        return task, None, a
    return None


def refill(session: Session, name: str, now: datetime) -> Task | None:
    """If a cleaner has nothing left, give them the next job and leave a notice for everyone involved.
    Returns the job, or None if they still have work or nothing is waiting."""
    if name not in CLEANERS or name in off_duty(session, now) or cleaner_queue(session, name, now):
        return None
    found = find_next_job(session, name, now)
    if found is None:
        return None
    task, previous, item = found
    task.assignee = name
    log(session, task.room_number, "moved" if previous else "given", now, actor="System", cleaner=name,
        note=f"from {previous}" if previous else None, task=task)
    why = WHY.get(item.reasons[0], "it needs doing") if item.reasons else "it needs doing"
    moved = f", moved from {previous}" if previous else ""
    session.add(Notice(cleaner=name, text=f"Room {task.room_number} is yours now{moved}: {why}.", created_at=now))
    if previous:
        session.add(Notice(cleaner=previous, text=f"Room {task.room_number} moved to {name} so it gets done in time.",
                           created_at=now))
    return task


def unseen_notices(session: Session, name: str) -> list[Notice]:
    get_cleaner_floor(name)
    query = select(Notice).where(Notice.cleaner == name, Notice.seen.is_(False)).order_by(Notice.created_at.desc())
    return list(session.exec(query))


def mark_seen(session: Session, notice_id: int) -> None:
    notice = session.get(Notice, notice_id)
    if notice is None:
        raise HTTPException(404, f"Notice {notice_id} not found.")
    notice.seen = True


# ---------- history and the staff report ----------

def history(session: Session, room_number: str, limit: int = 30) -> list[Activity]:
    """What happened to a room, newest first."""
    get_room(session, room_number)
    query = select(Activity).where(Activity.room_number == room_number).order_by(Activity.at.desc(), Activity.id.desc())
    return list(session.exec(query.limit(limit)))


GIVEN = {"assigned", "taken", "given", "moved", "sent_back"}  # the moment a cleaner got a job


def staff_today(session: Session, now: datetime) -> list[dict]:
    """For each cleaner, today at the hotel: on shift, open jobs, jobs done, the average minutes from getting a
    room to finishing it, and how many were finished after their deadline."""
    start = hotel_today_at(time(0, 0), now)
    load, off = workload(session), off_duty(session, now)
    report = {name: {"name": name, "floor": floor, "on_duty": name not in off, "open_jobs": load[name][0],
                     "done": 0, "late": 0, "minutes": []} for name, floor in CLEANERS.items()}
    got: dict[int, tuple[str, datetime]] = {}  # task id -> (cleaner, when they got it)
    # Look back a day for when a job was given, so a room given out before midnight still has a start time.
    since = start - timedelta(days=1)
    for a in session.exec(select(Activity).where(Activity.at >= since).order_by(Activity.at, Activity.id)):
        if a.action in GIVEN and a.task_id and a.cleaner:
            got[a.task_id] = (a.cleaner, to_utc(a.at))
        elif a.action in ("cleaned", "done") and a.cleaner in report and to_utc(a.at) >= start:
            row = report[a.cleaner]
            row["done"] += 1
            if a.action == "cleaned" and a.note:
                row["late"] += 1
            if a.task_id in got and got[a.task_id][0] == a.cleaner:
                row["minutes"].append((to_utc(a.at) - got[a.task_id][1]).total_seconds() / 60)
    for row in report.values():
        minutes = row.pop("minutes")
        row["avg_minutes"] = round(sum(minutes) / len(minutes)) if minutes else None
    return list(report.values())


# ---------- search and filters ----------

def parse_search(text: str) -> tuple[str, object] | None:
    """"103" = that room, "3" or "3xx" = floor 3, anything else = a guest's name."""
    text = text.strip().lower()
    if not text:
        return None
    if re.fullmatch(r"\d{3,4}", text):
        return ("room", text)
    floor = re.fullmatch(r"(\d{1,2})(xx)?", text)
    if floor:
        return ("floor", int(floor.group(1)))
    return ("guest", text)


def filter_rooms(session: Session, *, q: str | None = None, status: RoomStatus | None = None, floor: int | None = None,
                 cleaner: str | None = None, priority: bool = False, arriving: bool = False, unassigned: bool = False,
                 only: set[str] | None = None, limit: int = 25, offset: int = 0) -> tuple[list[Room], int]:
    """Filtering happens in the database, so it still works with thousands of rooms."""
    query = select(Room)
    search = parse_search(q or "")
    if search and search[0] == "room":
        query = query.where(Room.number == search[1])
    elif search and search[0] == "floor":
        query = query.where(Room.floor == search[1])
    elif search:
        query = query.where(func.lower(Room.guest_name).contains(search[1]))
    if status is not None:
        query = query.where(Room.status == status)
    if floor is not None:
        query = query.where(Room.floor == floor)
    if cleaner:
        query = query.where(Room.number.in_(
            select(Task.room_number).where(Task.assignee == cleaner, Task.status == TaskStatus.open)))
    if priority:
        query = query.where(Room.priority != Priority.normal)
    if arriving:
        query = query.where(Room.arriving_today.is_(True))
    if unassigned:
        query = query.where(Room.status == RoomStatus.dirty, Room.number.in_(select(Task.room_number).where(
            Task.status == TaskStatus.open, Task.kind == TaskKind.cleaning, Task.assignee.is_(None))))
    if only is not None:
        query = query.where(Room.number.in_(only))
    total = session.exec(select(func.count()).select_from(query.subquery())).one()
    page = query.order_by((Room.priority != Priority.normal).desc(), Room.arriving_today.desc(), Room.floor, Room.number)
    return list(session.exec(page.offset(offset).limit(limit))), total


def summary(session: Session, items: list[Attention]) -> dict[str, int]:
    """The counts across the top of the manager's board."""
    by_status = dict(session.exec(select(Room.status, func.count()).group_by(Room.status)).all())
    unassigned_dirty = session.exec(select(func.count()).select_from(Room).where(
        Room.status == RoomStatus.dirty, Room.number.in_(select(Task.room_number).where(
            Task.status == TaskStatus.open, Task.kind == TaskKind.cleaning, Task.assignee.is_(None))))).one()
    return {
        "dirty": by_status.get(RoomStatus.dirty, 0),
        "ready": by_status.get(RoomStatus.ready, 0),
        "occupied": by_status.get(RoomStatus.occupied, 0),
        "unassigned": unassigned_dirty,
        "priority": session.exec(select(func.count()).select_from(Room).where(Room.priority != Priority.normal)).one(),
        "overdue": sum("overdue" in a.reasons for a in items),
        "attention": len(items),
        "to_check": session.exec(select(func.count()).select_from(GuestRequest).where(
            GuestRequest.status == RequestStatus.needs_review)).one(),
    }


# ---------- booking updates (may repeat or arrive late) ----------

def to_utc(moment: datetime) -> datetime:
    """Booking systems may send any offset (or none, which we read as UTC)."""
    if moment.tzinfo is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def apply_booking_event(session: Session, event_id: str, type_: str, room_number: str, occurred_at: datetime) -> str:
    """Returns what happened: applied, duplicate, out_of_order or unknown_room."""
    if session.get(BookingEvent, event_id) is not None:
        return "duplicate"
    occurred_at = to_utc(occurred_at)
    room = session.get(Room, room_number)
    if room is None:
        result = "unknown_room"
    elif room.last_event_at is not None and occurred_at <= room.last_event_at:
        # Something newer already happened to this room, so this update is stale.
        result = "out_of_order"
    else:
        if type_ == "checkout":
            check_out(session, room, occurred_at, actor="Booking system")
        else:
            check_in(session, room, occurred_at, actor="Booking system")
        result = "applied"
    session.add(BookingEvent(event_id=event_id, type=type_, room_number=room_number, occurred_at=occurred_at, result=result))
    return result


# ---------- guest requests ----------

def interpret_request(session: Session, request: GuestRequest) -> None:
    """Ask the AI to turn the guest's words into tasks and notes.

    The request row is already saved, so whatever happens here the guest's words stay on file.
    Anything the AI is unsure about, or any failure, puts the request in front of a person.
    """
    try:
        result = ai.interpret_request(request.text)
    except ai.AIUnavailable as error:
        request.status = RequestStatus.needs_review
        request.reason = str(error)
        return

    for item in result.items:
        kind = TaskKind.note if item.kind == "note" else TaskKind.request
        session.add(Task(room_number=request.room_number, kind=kind, title=item.title,
                         source=TaskSource.guest, request_id=request.id))
    if result.needs_review:
        request.status = RequestStatus.needs_review
        request.reason = result.reason
    else:
        request.status = RequestStatus.processed
        request.reason = None


def tasks_for_request(session: Session, request_id: int) -> list[Task]:
    return list(session.exec(select(Task).where(Task.request_id == request_id).order_by(Task.id)))


def now() -> datetime:
    return utcnow()
