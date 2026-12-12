from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from app import housekeeping as hk
from app.db import get_session
from app.models import GuestRequest, RequestStatus, Task, TaskKind, TaskSource
from app.routes.rooms import request_out
from app.schemas import GuestRequestOut, TaskFromRequest

router = APIRouter(prefix="/api/requests", tags=["guest requests"])


def _needs_review(session: Session, request_id: int) -> GuestRequest:
    request = hk.get_request(session, request_id)
    if request.status != RequestStatus.needs_review:
        raise HTTPException(409, "This request has already been handled.")
    return request


@router.get("", response_model=list[GuestRequestOut])
def list_requests(status: RequestStatus | None = None, session: Session = Depends(get_session)):
    """Guest requests, newest first. Use ?status=needs_review for the ones a person must read."""
    query = select(GuestRequest).order_by(GuestRequest.created_at.desc())
    if status is not None:
        query = query.where(GuestRequest.status == status)
    return [request_out(session, r) for r in session.exec(query)]


@router.post("/{request_id}/retry", response_model=GuestRequestOut)
def retry(request_id: int, session: Session = Depends(get_session)):
    """Ask the AI again. Only for requests where nothing was added yet, so nothing is duplicated."""
    request = _needs_review(session, request_id)
    if hk.tasks_for_request(session, request.id):
        raise HTTPException(409, "Part of this request was already added. Add the rest as a task instead.")
    hk.interpret_request(session, request)
    session.commit()
    session.refresh(request)
    return request_out(session, request)


@router.post("/{request_id}/add-task", response_model=GuestRequestOut)
def add_task(request_id: int, body: TaskFromRequest, session: Session = Depends(get_session)):
    """A person read the request and turns it into a task with their own wording."""
    request = _needs_review(session, request_id)
    session.add(Task(room_number=request.room_number, kind=TaskKind.request, title=body.title.strip(),
                     source=TaskSource.staff, request_id=request.id))
    request.status = RequestStatus.resolved
    session.commit()
    session.refresh(request)
    return request_out(session, request)


@router.post("/{request_id}/dismiss", response_model=GuestRequestOut)
def dismiss(request_id: int, session: Session = Depends(get_session)):
    """A person read the request and decided no housekeeping task is needed."""
    request = _needs_review(session, request_id)
    request.status = RequestStatus.resolved
    session.commit()
    session.refresh(request)
    return request_out(session, request)
