from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.dependencies import get_current_user
from app.database import get_db
from app.models import Reservation, ReservationSeat, Showtime, User, UserRole
from app.schemas.reservation import (
    ReservationCreate,
    ReservationResponse,
    build_reservation_response,
)
from app.services.reservations import (
    cancel_reservation,
    create_reservation,
    get_reservation_with_details,
)

router = APIRouter(prefix="/reservations", tags=["Reservations"])


@router.post("", response_model=ReservationResponse, status_code=status.HTTP_201_CREATED)
def book_seats(
    payload: ReservationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    reservation = create_reservation(
        db=db,
        user_id=current_user.id,
        showtime_id=payload.showtime_id,
        seat_ids=payload.seat_ids,
    )
    return build_reservation_response(reservation)


# Defined before /{reservation_id} so FastAPI doesn't try to parse "me" as an integer.
@router.get("/me", response_model=list[ReservationResponse])
def list_my_reservations(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    reservations = list(
        db.scalars(
            select(Reservation)
            .options(
                selectinload(Reservation.showtime).selectinload(Showtime.movie),
                selectinload(Reservation.showtime).selectinload(Showtime.auditorium),
                selectinload(Reservation.reservation_seats).selectinload(
                    ReservationSeat.seat
                ),
            )
            .where(Reservation.user_id == current_user.id)
            .order_by(Reservation.created_at.desc())
        ).all()
    )
    return [build_reservation_response(res) for res in reservations]


@router.get("/{reservation_id}", response_model=ReservationResponse)
def get_reservation(
    reservation_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    reservation = get_reservation_with_details(db, reservation_id)
    if reservation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Reservation not found.",
        )
    if (
        reservation.user_id != current_user.id
        and current_user.role != UserRole.ADMIN
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view this reservation.",
        )
    return build_reservation_response(reservation)


@router.patch("/{reservation_id}/cancel", response_model=ReservationResponse)
def cancel_my_reservation(
    reservation_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    reservation = get_reservation_with_details(db, reservation_id)
    if reservation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Reservation not found.",
        )
    if (
        reservation.user_id != current_user.id
        and current_user.role != UserRole.ADMIN
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to cancel this reservation.",
        )
    updated = cancel_reservation(db, reservation)
    return build_reservation_response(updated)