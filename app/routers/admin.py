from decimal import Decimal, ROUND_HALF_UP

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.dependencies import require_admin
from app.database import get_db
from app.models import (
    Movie,
    Reservation,
    ReservationSeat,
    ReservationStatus,
    Showtime,
    User,
    UserRole,
)
from app.schemas.reservation import (
    AdminReservationResponse,
    AdminSummaryReport,
    MovieReportItem,
    ShowtimeReportItem,
    build_admin_reservation_response,
)
from app.schemas.user import UserResponse
from app.services.scheduling import to_utc_aware

router = APIRouter(prefix="/admin", tags=["Admin"])


def _to_money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _calc_occupancy(sold: int, capacity: int) -> float:
    return round((sold / capacity) * 100, 2) if capacity > 0 else 0.0


@router.get("/users", response_model=list[UserResponse])
def list_users(
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_admin),
):
    return list(db.scalars(select(User).order_by(User.id)))


@router.patch("/users/{user_id}/promote", response_model=UserResponse)
def promote_user_to_admin(
    user_id: int,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_admin),
):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found.",
        )
    if user.role == UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User is already an admin.",
        )

    user.role = UserRole.ADMIN
    db.commit()
    db.refresh(user)
    return user


@router.get("/reservations", response_model=list[AdminReservationResponse])
def list_all_reservations(
    status_filter: ReservationStatus | None = Query(default=None, alias="status"),
    showtime_id: int | None = Query(default=None),
    movie_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_admin),
):
    stmt = (
        select(Reservation)
        .options(
            selectinload(Reservation.user),
            selectinload(Reservation.showtime).selectinload(Showtime.movie),
            selectinload(Reservation.showtime).selectinload(Showtime.auditorium),
            selectinload(Reservation.reservation_seats).selectinload(
                ReservationSeat.seat
            ),
        )
        .order_by(Reservation.created_at.desc())
    )

    if status_filter is not None:
        stmt = stmt.where(Reservation.status == status_filter)
    if showtime_id is not None:
        stmt = stmt.where(Reservation.showtime_id == showtime_id)
    if movie_id is not None:
        stmt = stmt.join(Showtime, Reservation.showtime_id == Showtime.id).where(
            Showtime.movie_id == movie_id
        )

    reservations = list(db.scalars(stmt).all())
    return [build_admin_reservation_response(res) for res in reservations]


@router.get("/reports/summary", response_model=AdminSummaryReport)
def get_summary_report(
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_admin),
):
    total_movies = db.scalar(select(func.count()).select_from(Movie)) or 0

    showtimes = list(
        db.scalars(
            select(Showtime)
            .options(selectinload(Showtime.movie), selectinload(Showtime.auditorium))
            .order_by(Showtime.start_time)
        ).all()
    )

    # Separate grouped queries prevent double-counting revenue when joining seats.
    status_rows = db.execute(
        select(Reservation.status, func.count(Reservation.id)).group_by(
            Reservation.status
        )
    ).all()
    status_counts = {row[0]: row[1] for row in status_rows}
    confirmed_reservations = status_counts.get(ReservationStatus.CONFIRMED, 0)
    cancelled_reservations = status_counts.get(ReservationStatus.CANCELLED, 0)

    total_revenue = _to_money(
        db.scalar(
            select(func.coalesce(func.sum(Reservation.total_price), 0)).where(
                Reservation.status == ReservationStatus.CONFIRMED
            )
        )
    )

    seat_stats_rows = db.execute(
        select(
            ReservationSeat.showtime_id,
            func.count(ReservationSeat.id),
            func.coalesce(func.sum(ReservationSeat.seat_price), 0),
        )
        .where(ReservationSeat.is_active.is_(True))
        .group_by(ReservationSeat.showtime_id)
    ).all()
    seat_stats = {row[0]: (row[1], _to_money(row[2])) for row in seat_stats_rows}

    by_showtime: list[ShowtimeReportItem] = []
    movie_buckets: dict[int, dict] = {}
    total_seats_capacity = 0
    total_seats_sold = 0

    for st in showtimes:
        capacity = st.auditorium.total_capacity
        sold, revenue = seat_stats.get(st.id, (0, Decimal("0.00")))
        total_seats_capacity += capacity
        total_seats_sold += sold

        by_showtime.append(
            ShowtimeReportItem(
                showtime_id=st.id,
                movie_id=st.movie_id,
                movie_title=st.movie.title,
                auditorium_name=st.auditorium.name,
                start_time=to_utc_aware(st.start_time),
                total_capacity=capacity,
                seats_sold=sold,
                seats_available=capacity - sold,
                occupancy_percent=_calc_occupancy(sold, capacity),
                revenue=revenue,
            )
        )

        bucket = movie_buckets.setdefault(
            st.movie_id,
            {
                "movie_id": st.movie_id,
                "movie_title": st.movie.title,
                "showtime_count": 0,
                "total_capacity": 0,
                "seats_sold": 0,
                "revenue": Decimal("0.00"),
            },
        )
        bucket["showtime_count"] += 1
        bucket["total_capacity"] += capacity
        bucket["seats_sold"] += sold
        bucket["revenue"] += revenue

    by_movie = [
        MovieReportItem(
            movie_id=b["movie_id"],
            movie_title=b["movie_title"],
            showtime_count=b["showtime_count"],
            total_capacity=b["total_capacity"],
            seats_sold=b["seats_sold"],
            occupancy_percent=_calc_occupancy(b["seats_sold"], b["total_capacity"]),
            revenue=_to_money(b["revenue"]),
        )
        for b in movie_buckets.values()
    ]
    by_movie.sort(key=lambda m: (-m.revenue, m.movie_title))

    return AdminSummaryReport(
        total_movies=total_movies,
        total_showtimes=len(showtimes),
        total_reservations=confirmed_reservations + cancelled_reservations,
        confirmed_reservations=confirmed_reservations,
        cancelled_reservations=cancelled_reservations,
        total_seats_capacity=total_seats_capacity,
        total_seats_sold=total_seats_sold,
        overall_occupancy_percent=_calc_occupancy(
            total_seats_sold, total_seats_capacity
        ),
        total_revenue=total_revenue,
        by_movie=by_movie,
        by_showtime=by_showtime,
    )