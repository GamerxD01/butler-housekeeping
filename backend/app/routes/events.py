from fastapi import APIRouter, Depends
from sqlmodel import Session

from app import housekeeping as hk
from app.db import get_session
from app.schemas import BookingEventIn, BookingEventResult

router = APIRouter(prefix="/api/events", tags=["booking updates"])


@router.post("", response_model=list[BookingEventResult])
def receive_events(events: list[BookingEventIn], session: Session = Depends(get_session)):
    """Booking updates from the property system. They may repeat or arrive late:
    a repeated event_id is ignored, and so is an update older than the room's latest change."""
    results = []
    for event in events:
        result = hk.apply_booking_event(session, event.event_id, event.type, event.room, event.occurred_at)
        session.flush()  # so a repeat later in the same batch is seen
        results.append(BookingEventResult(event_id=event.event_id, result=result))
    session.commit()
    return results
