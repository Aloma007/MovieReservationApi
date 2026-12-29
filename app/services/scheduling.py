from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Showtime


def to_utc_naive(dt: datetime) -> datetime:
    """Normalize any datetime to naive UTC for consistent SQLite storage and comparisons."""
    if dt.tzinfo is None:
        return dt
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def to_utc_aware(dt: datetime) -> datetime:
    """Attach UTC timezone info so API responses always serialize cleanly with Z."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def find_overlapping_showtime(
    db: Session,
    auditorium_id: int,
    new_start: datetime,
    new_end: datetime,
) -> Showtime | None:
    """
    Two intervals [new_start, new_end) and [existing_start, existing_end) overlap
    if and only if existing_start < new_end AND existing_end > new_start.
    Strict < and > allow back-to-back screenings (e.g. ending at 18:00, next at 18:00).
    """
    return db.scalar(
        select(Showtime)
        .where(
            Showtime.auditorium_id == auditorium_id,
            Showtime.start_time < new_end,
            Showtime.end_time > new_start,
        )
        .order_by(Showtime.start_time)
        .limit(1)
    )