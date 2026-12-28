"""Views for a large hotel: the manager's overview, the Needs attention list, and each cleaner's queue."""

from fastapi import APIRouter, Depends, Query
from sqlmodel import Session, select

from app import housekeeping as hk
from app.db import get_session
from app.models import Priority, Room
from app.routes.rooms import rooms_out
from app.schemas import CleanerOut, Config, FloorRow, NoticeOut, Overview, QueueItem, RoomOut, StaffToday, Tile
from app.seed import reset

router = APIRouter(prefix="/api", tags=["board"])


@router.get("/overview", response_model=Overview)
def overview(session: Session = Depends(get_session)):
    """The counts for the summary bar, and every room as a small tile for the floor grid (about 20 KB at 500 rooms)."""
    items = hk.attention_list(session, hk.now())
    flagged = {a.room.number: a.reasons for a in items}
    floors: dict[int, list[Tile]] = {}
    for room in session.exec(select(Room).order_by(Room.floor, Room.number)):
        reasons = flagged.get(room.number, [])
        floors.setdefault(room.floor, []).append(Tile(
            number=room.number, status=room.status, priority=room.priority != Priority.normal,
            overdue="overdue" in reasons, attention=bool(reasons)))
    return Overview(summary=hk.summary(session, items),
                    floors=[FloorRow(floor=f, rooms=tiles) for f, tiles in sorted(floors.items(), reverse=True)])


@router.get("/attention", response_model=list[RoomOut])
def attention(
    cleaner: str | None = Query(None, description="A cleaner's own list; leave out for the manager's"),
    floor: int | None = None,
    reason: str | None = Query(None, description="e.g. overdue, unassigned, open_request"),
    session: Session = Depends(get_session),
):
    """Rooms that need action, most urgent first. A room drops off as soon as its reason is resolved."""
    items = hk.attention_list(session, hk.now(), floor=floor)
    if cleaner:
        items = hk.attention_for_cleaner(items, cleaner)
    if reason:
        items = [a for a in items if reason in a.reasons]
    return rooms_out(session, [a.room for a in items])


@router.get("/cleaners", response_model=list[CleanerOut])
def list_cleaners(session: Session = Depends(get_session)):
    load, off = hk.workload(session), hk.off_duty(session, hk.now())
    return [CleanerOut(name=name, floor=floor, open_jobs=load[name][0], on_duty=name not in off)
            for name, floor in hk.CLEANERS.items()]


@router.post("/cleaners/{name}/off-shift")
def off_shift(name: str, session: Session = Depends(get_session)) -> dict[str, int]:
    """Gone for the day (sick, shift over): their open jobs go back to the pool and they get no new work."""
    released = hk.send_home(session, name, hk.now())
    session.commit()
    return {"released": released}


@router.post("/cleaners/{name}/on-shift", status_code=204)
def on_shift(name: str, session: Session = Depends(get_session)):
    hk.back_on_shift(session, name)
    session.commit()


@router.get("/staff/today", response_model=list[StaffToday])
def staff_today(session: Session = Depends(get_session)):
    """Each cleaner today: on shift, open jobs, done, average minutes from getting a room to finishing it, late."""
    return hk.staff_today(session, hk.now())


def queue_out(session: Session, name: str) -> list[QueueItem]:
    queue = hk.cleaner_queue(session, name, hk.now())
    rooms = {r.number: r for r in rooms_out(session, list({room.number: room for _, room in queue}.values()))}
    return [QueueItem(task=next(t for t in rooms[room.number].open_tasks if t.id == task.id), room=rooms[room.number])
            for task, room in queue]


@router.get("/cleaners/{name}/queue", response_model=list[QueueItem])
def cleaner_queue(name: str, session: Session = Depends(get_session)):
    """A cleaner's jobs in the order to do them: priority first, then ready-by, then oldest."""
    return queue_out(session, name)


@router.post("/cleaners/{name}/next", response_model=list[QueueItem])
def next_job(name: str, session: Session = Depends(get_session)):
    """A cleaner with nothing left asks for work: they get the most urgent waiting job (see hk.refill).
    Returns their queue, which stays empty if nothing is waiting."""
    hk.refill(session, name, hk.now())
    session.commit()
    return queue_out(session, name)


@router.get("/cleaners/{name}/notices", response_model=list[NoticeOut])
def notices(name: str, session: Session = Depends(get_session)):
    """Messages the cleaner hasn't dismissed yet, newest first."""
    return [NoticeOut(id=n.id, text=n.text, created_at=hk.to_utc(n.created_at)) for n in hk.unseen_notices(session, name)]


@router.post("/notices/{notice_id}/seen", status_code=204)
def notice_seen(notice_id: int, session: Session = Depends(get_session)):
    hk.mark_seen(session, notice_id)
    session.commit()


@router.get("/config", response_model=Config)
def config():
    return Config(hotel_tz=hk.HOTEL_TZ.key, check_in=hk.CHECK_IN_TIME.strftime("%H:%M"))


@router.post("/demo/reset", status_code=204)
def reset_demo(session: Session = Depends(get_session)):
    """Put the 500 demo rooms back, with times relative to now."""
    reset(session)
