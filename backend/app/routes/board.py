"""Views for a large hotel: the manager's overview, the Needs attention list, and each cleaner's queue."""

from fastapi import APIRouter, Depends, Query
from sqlmodel import Session, select

from app import housekeeping as hk
from app.db import get_session
from app.models import Priority, Room
from app.routes.rooms import rooms_out
from app.schemas import CleanerOut, Config, FloorRow, Overview, QueueItem, RoomOut, Tile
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
    load = hk.workload(session)
    return [CleanerOut(name=name, floor=floor, open_jobs=load[name][0]) for name, floor in hk.CLEANERS.items()]


@router.get("/cleaners/{name}/queue", response_model=list[QueueItem])
def cleaner_queue(name: str, session: Session = Depends(get_session)):
    """A cleaner's jobs in the order to do them: priority first, then ready-by, then oldest."""
    queue = hk.cleaner_queue(session, name, hk.now())
    rooms = {r.number: r for r in rooms_out(session, list({room.number: room for _, room in queue}.values()))}
    return [QueueItem(task=next(t for t in rooms[room.number].open_tasks if t.id == task.id), room=rooms[room.number])
            for task, room in queue]


@router.get("/config", response_model=Config)
def config():
    return Config(hotel_tz=hk.HOTEL_TZ.key, check_in=hk.CHECK_IN_TIME.strftime("%H:%M"))


@router.post("/demo/reset", status_code=204)
def reset_demo(session: Session = Depends(get_session)):
    """Put the 500 demo rooms back, with times relative to now."""
    reset(session)
