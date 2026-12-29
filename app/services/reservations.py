from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.models import (
    Reservation,
    ReservationSeat,
    ReservationStatus,
    Seat,
    SeatTier,
    Showtime,
)
from app.services.scheduling import to_utc_naive

VIP_PRICE_MULTIPLIER = Decimal("1.50")


def compute_seat_price(base_price: Decimal, tier: SeatTier) -> Decimal:
    multiplier = VIP_PRICE_MULTIPLIER if tier == SeatTier.VIP else Decimal("1.00")
    return (base_price * multiplier).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def format_seat_label(row_label: str, seat_number: int) -> str:
    return f"{row_label}{seat_number}"


def get_reservation_with_details(db: Session, reservation_id: int) -> Reservation | None:
    return db.scalar(
        select(Reservation)
        .options(
            selectinload(Reservation.user),
            selectinload(Reservation.showtime).selectinload(Showtime.movie),
            selectinload(Reservation.showtime).selectinload(Showtime.auditorium),
            selectinload(Reservation.reservation_seats).selectinload(ReservationSeat.seat),
        )
        .where(Reservation.id == reservation_id)
    )


def create_reservation(
    db: Session,
    user_id: int,
    showtime_id: int,
    seat_ids: list[int],
) -> Reservation:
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

    now_utc = to_utc_naive(datetime.now(timezone.utc))
    if to_utc_naive(showtime.start_time) <= now_utc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot reserve seats for a showtime that has already started.",
        )

    seats = list(
        db.scalars(
            select(Seat).where(
                Seat.id.in_(seat_ids),
                Seat.auditorium_id == showtime.auditorium_id,
            )
        ).all()
    )
    if len(seats) != len(seat_ids):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="One or more selected seats do not exist in this showtime's auditorium.",
        )

    # Pre-check gives a friendly error naming the exact seats already taken.
    already_reserved = list(
        db.scalars(
            select(ReservationSeat)
            .options(selectinload(ReservationSeat.seat))
            .where(
                ReservationSeat.showtime_id == showtime_id,
                ReservationSeat.seat_id.in_(seat_ids),
                ReservationSeat.is_active.is_(True),
            )
        ).all()
    )
    if already_reserved:
        taken_labels = sorted(
            format_seat_label(rs.seat.row_label, rs.seat.seat_number)
            for rs in already_reserved
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Seats already reserved: {', '.join(taken_labels)}.",
        )

    seat_prices = [
        (seat, compute_seat_price(showtime.base_price, seat.tier))
        for seat in seats
    ]
    total_price = sum((price for _, price in seat_prices), Decimal("0.00"))

    reservation = Reservation(
        user_id=user_id,
        showtime_id=showtime.id,
        status=ReservationStatus.CONFIRMED,
        total_price=total_price,
    )
    db.add(reservation)
    try:
        db.flush()  # Gets reservation.id inside the transaction
        for seat, price in seat_prices:
            db.add(
                ReservationSeat(
                    reservation_id=reservation.id,
                    showtime_id=showtime.id,
                    seat_id=seat.id,
                    seat_price=price,
                    is_active=True,
                )
            )
        # Partial unique index uq_active_showtime_seat blocks simultaneous race conditions here.
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="One or more selected seats were just reserved by another user. Please refresh the seat map.",
        )

    loaded = get_reservation_with_details(db, reservation.id)
    assert loaded is not None
    return loaded


def cancel_reservation(db: Session, reservation: Reservation) -> Reservation:
    if reservation.status == ReservationStatus.CANCELLED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Reservation is already cancelled.",
        )

    now_utc = to_utc_naive(datetime.now(timezone.utc))
    if to_utc_naive(reservation.showtime.start_time) <= now_utc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot cancel a reservation for a showtime that has already started or passed.",
        )

    reservation.status = ReservationStatus.CANCELLED
    for rs in reservation.reservation_seats:
        rs.is_active = False

    db.commit()

    loaded = get_reservation_with_details(db, reservation.id)
    assert loaded is not None
    return loaded