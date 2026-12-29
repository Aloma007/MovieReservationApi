from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.dependencies import require_admin
from app.database import get_db
from app.models import (
    Auditorium,
    Movie,
    Reservation,
    ReservationSeat,
    Seat,
    Showtime,
    User,
)
from app.schemas.reservation import SeatAvailabilityItem, ShowtimeSeatMapResponse
from app.schemas.theater import (
    AuditoriumResponse,
    ShowtimeCreate,
    ShowtimeResponse,
    build_showtime_response,
)
from app.services.reservations import compute_seat_price, format_seat_label
from app.services.scheduling import (
    find_overlapping_showtime,
    to_utc_aware,
    to_utc_naive,
)

auditoriums_router = APIRouter(prefix="/auditoriums", tags=["Auditoriums"])
router = APIRouter(prefix="/showtimes", tags=["Showtimes"])


@auditoriums_router.get("", response_model=list[AuditoriumResponse])
def list_auditoriums(db: Session = Depends(get_db)):
    return list(db.scalars(select(Auditorium).order_by(Auditorium.id)))


@router.get("", response_model=list[ShowtimeResponse])
def list_showtimes(
    show_date: date | None = Query(
        default=None,
        description="Filter showtimes on this UTC date (YYYY-MM-DD).",
    ),
    movie_id: int | None = Query(default=None),
    auditorium_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
):
    stmt = (
        select(Showtime)
        .options(selectinload(Showtime.movie), selectinload(Showtime.auditorium))
        .order_by(Showtime.start_time)
    )

    if show_date is not None:
        day_start = datetime.combine(show_date, time.min)
        day_end = day_start + timedelta(days=1)
        stmt = stmt.where(
            Showtime.start_time >= day_start,
            Showtime.start_time < day_end,
        )

    if movie_id is not None:
        stmt = stmt.where(Showtime.movie_id == movie_id)

    if auditorium_id is not None:
        stmt = stmt.where(Showtime.auditorium_id == auditorium_id)

    showtimes = list(db.scalars(stmt).all())
    return [build_showtime_response(st) for st in showtimes]


@router.get("/{showtime_id}", response_model=ShowtimeResponse)
def get_showtime(showtime_id: int, db: Session = Depends(get_db)):
    showtime = db.scalar(
        select(Showtime)
        .options(selectinload(Showtime.movie), selectinload(Showtime.auditorium))
        .where(Showtime.id == showtime_id)
    )
    if showtime is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Showtime not found.",
        )
    return build_showtime_response(showtime)


@router.get("/{showtime_id}/seats", response_model=ShowtimeSeatMapResponse)
def get_showtime_seat_map(showtime_id: int, db: Session = Depends(get_db)):
    showtime = db.scalar(
        select(Showtime)
        .options(selectinload(Showtime.movie), selectinload(Showtime.auditorium))
        .where(Showtime.id == showtime_id)
    )
    if showtime is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Showtime not found.",
        )

    seats = list(
        db.scalars(
            select(Seat).where(Seat.auditorium_id == showtime.auditorium_id)
        ).all()
    )
    seats.sort(key=lambda s: (len(s.row_label), s.row_label, s.seat_number))

    reserved_seat_ids = set(
        db.scalars(
            select(ReservationSeat.seat_id).where(
                ReservationSeat.showtime_id == showtime_id,
                ReservationSeat.is_active.is_(True),
            )
        ).all()
    )

    seat_items = [
        SeatAvailabilityItem(
            id=seat.id,
            row_label=seat.row_label,
            seat_number=seat.seat_number,
            label=format_seat_label(seat.row_label, seat.seat_number),
            tier=seat.tier,
            price=compute_seat_price(showtime.base_price, seat.tier),
            is_available=seat.id not in reserved_seat_ids,
        )
        for seat in seats
    ]

    total_capacity = len(seat_items)
    reserved_count = len(reserved_seat_ids)
    return ShowtimeSeatMapResponse(
        showtime_id=showtime.id,
        movie_id=showtime.movie_id,
        movie_title=showtime.movie.title,
        auditorium_id=showtime.auditorium_id,
        auditorium_name=showtime.auditorium.name,
        start_time=to_utc_aware(showtime.start_time),
        end_time=to_utc_aware(showtime.end_time),
        base_price=showtime.base_price,
        total_capacity=total_capacity,
        reserved_count=reserved_count,
        available_count=total_capacity - reserved_count,
        seats=seat_items,
    )


@router.post("", response_model=ShowtimeResponse, status_code=status.HTTP_201_CREATED)
def create_showtime(
    payload: ShowtimeCreate,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_admin),
):
    movie = db.get(Movie, payload.movie_id)
    if movie is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Movie not found.",
        )

    auditorium = db.get(Auditorium, payload.auditorium_id)
    if auditorium is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Auditorium not found.",
        )

    start_utc = to_utc_naive(payload.start_time)
    now_utc = to_utc_naive(datetime.now(timezone.utc))
    if start_utc <= now_utc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Showtime start time must be in the future.",
        )

    end_utc = start_utc + timedelta(
        minutes=movie.duration_minutes + payload.cleanup_buffer_minutes
    )

    conflict = find_overlapping_showtime(db, auditorium.id, start_utc, end_utc)
    if conflict is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Overlaps with existing showtime #{conflict.id} in {auditorium.name} "
                f"({conflict.start_time.isoformat()}Z to {conflict.end_time.isoformat()}Z)."
            ),
        )

    showtime = Showtime(
        movie_id=movie.id,
        auditorium_id=auditorium.id,
        start_time=start_utc,
        end_time=end_utc,
        base_price=payload.base_price,
    )
    db.add(showtime)
    db.commit()
    db.refresh(showtime)
    return build_showtime_response(showtime)


@router.delete("/{showtime_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_showtime(
    showtime_id: int,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_admin),
):
    showtime = db.get(Showtime, showtime_id)
    if showtime is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Showtime not found.",
        )

    has_reservations = db.scalar(
        select(Reservation.id)
        .where(Reservation.showtime_id == showtime_id)
        .limit(1)
    )
    if has_reservations is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete a showtime that has existing reservations.",
        )

    db.delete(showtime)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)