"""Late announcement supplement intake and original/copy checkback reads."""
from fastapi import APIRouter, Depends, Query

from core.access import allow
from core.db import transaction
from domain import announcement_records, event_book
from domain.contracts import SupplementBatchInput

router = APIRouter(tags=["公告补录与原件复印件回查"])


@router.post("/banquets/{code}/announcement-batches", status_code=201)
def supplement(code: str, body: SupplementBatchInput, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        event_book.event(conn, code)
        return announcement_records.import_batch(conn, code, body, actor["username"])


@router.get("/banquets/{code}/announcements")
def list_announcements(
    code: str,
    kind: str = Query("all", pattern="^(all|original|copy)$"),
    hall: str | None = Query(default=None, min_length=2, max_length=48),
    text: str | None = Query(default=None, min_length=1, max_length=240),
    batch_ref: str | None = Query(default=None, min_length=2, max_length=48),
    limit: int = Query(300, ge=1, le=500),
    _actor=Depends(allow()),
):
    with transaction() as conn:
        event_book.event(conn, code)
        return announcement_records.list_records(
            conn, code, kind=kind, hall=hall, text=text,
            batch_ref=batch_ref, limit=limit,
        )


@router.get("/banquets/{code}/announcement-checkback")
def checkback(
    code: str,
    text: str = Query(..., min_length=1, max_length=240),
    _actor=Depends(allow()),
):
    with transaction() as conn:
        event_book.event(conn, code)
        return announcement_records.same_text_checkback(conn, code, text)
