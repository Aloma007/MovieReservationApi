from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator

from app.models import Reservation, ReservationStatus, SeatTier
from app.services.reservations import format_seat_label
from app.services.scheduling import to_utc_aware


class SeatAvailabilityItem(BaseModel):
    id: int
    row_label: str
    seat_number: int
    label: str
    tier: SeatTier
    price: Decimal
    is_available: bool


class ShowtimeSeatMapResponse(BaseModel):
    showtime_id: int
    movie_id: int
    movie_title: str
    auditorium_id: int
    auditorium_name: str
    start_time: datetime
    end_time: datetime
    base_price: Decimal
    total_capacity: int
    reserved_count: int
    available_count: int
    seats: list[SeatAvailabilityItem]


class ReservationCreate(BaseModel):
    showtime_id: int
    seat_ids: list[int] = Field(min_length=1, max_length=20)

    @field_validator("seat_ids")
    @classmethod
    def validate_unique_seats(cls, value: list[int]) -> list[int]:
        if len(set(value)) != len(value):
            raise ValueError("Duplicate seat IDs are not allowed.")
        return value


class ReservationSeatResponse(BaseModel):
    seat_id: int
    row_label: str
    seat_number: int
    label: str
    tier: SeatTier
    seat_price: Decimal
    is_active: bool


class ReservationResponse(BaseModel):
    id: int
    user_id: int
    showtime_id: int
    movie_title: str
    auditorium_name: str
    start_time: datetime
    end_time: datetime
    status: ReservationStatus
    total_price: Decimal
    created_at: datetime
    seats: list[ReservationSeatResponse]


class AdminReservationResponse(ReservationResponse):
    user_full_name: str
    user_email: str


class ShowtimeReportItem(BaseModel):
    showtime_id: int
    movie_id: int
    movie_title: str
    auditorium_name: str
    start_time: datetime
    total_capacity: int
    seats_sold: int
    seats_available: int
    occupancy_percent: float
    revenue: Decimal


class MovieReportItem(BaseModel):
    movie_id: int
    movie_title: str
    showtime_count: int
    total_capacity: int
    seats_sold: int
    occupancy_percent: float
    revenue: Decimal


class AdminSummaryReport(BaseModel):
    total_movies: int
    total_showtimes: int
    total_reservations: int
    confirmed_reservations: int
    cancelled_reservations: int
    total_seats_capacity: int
    total_seats_sold: int
    overall_occupancy_percent: float
    total_revenue: Decimal
    by_movie: list[MovieReportItem]
    by_showtime: list[ShowtimeReportItem]


def _build_seat_items(reservation: Reservation) -> list[ReservationSeatResponse]:
    sorted_seats = sorted(
        reservation.reservation_seats,
        key=lambda rs: (len(rs.seat.row_label), rs.seat.row_label, rs.seat.seat_number),
    )
    return [
        ReservationSeatResponse(
            seat_id=rs.seat_id,
            row_label=rs.seat.row_label,
            seat_number=rs.seat.seat_number,
            label=format_seat_label(rs.seat.row_label, rs.seat.seat_number),
            tier=rs.seat.tier,
            seat_price=rs.seat_price,
            is_active=rs.is_active,
        )
        for rs in sorted_seats
    ]


def build_reservation_response(reservation: Reservation) -> ReservationResponse:
    return ReservationResponse(
        id=reservation.id,
        user_id=reservation.user_id,
        showtime_id=reservation.showtime_id,
        movie_title=reservation.showtime.movie.title,
        auditorium_name=reservation.showtime.auditorium.name,
        start_time=to_utc_aware(reservation.showtime.start_time),
        end_time=to_utc_aware(reservation.showtime.end_time),
        status=reservation.status,
        total_price=reservation.total_price,
        created_at=to_utc_aware(reservation.created_at),
        seats=_build_seat_items(reservation),
    )


def build_admin_reservation_response(
    reservation: Reservation,
) -> AdminReservationResponse:
    return AdminReservationResponse(
        id=reservation.id,
        user_id=reservation.user_id,
        user_full_name=reservation.user.full_name,
        user_email=reservation.user.email,
        showtime_id=reservation.showtime_id,
        movie_title=reservation.showtime.movie.title,
        auditorium_name=reservation.showtime.auditorium.name,
        start_time=to_utc_aware(reservation.showtime.start_time),
        end_time=to_utc_aware(reservation.showtime.end_time),
        status=reservation.status,
        total_price=reservation.total_price,
        created_at=to_utc_aware(reservation.created_at),
        seats=_build_seat_items(reservation),
    )