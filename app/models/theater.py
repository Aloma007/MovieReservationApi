import enum
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class SeatTier(str, enum.Enum):
    REGULAR = "regular"
    VIP = "vip"


class Auditorium(Base):
    __tablename__ = "auditoriums"
    __table_args__ = (
        CheckConstraint("total_capacity > 0", name="ck_auditorium_capacity_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    total_capacity: Mapped[int] = mapped_column(Integer, nullable=False)

    seats: Mapped[list["Seat"]] = relationship(back_populates="auditorium")
    showtimes: Mapped[list["Showtime"]] = relationship(back_populates="auditorium")


class Seat(Base):
    __tablename__ = "seats"
    __table_args__ = (
        UniqueConstraint("auditorium_id", "row_label", "seat_number", name="uq_auditorium_seat"),
        CheckConstraint("seat_number > 0", name="ck_seat_number_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    auditorium_id: Mapped[int] = mapped_column(
        ForeignKey("auditoriums.id", ondelete="CASCADE"),
        nullable=False,
    )
    row_label: Mapped[str] = mapped_column(String(5), nullable=False)
    seat_number: Mapped[int] = mapped_column(Integer, nullable=False)
    tier: Mapped[SeatTier] = mapped_column(
        Enum(SeatTier, name="seat_tier", values_callable=lambda x: [e.value for e in x]),
        default=SeatTier.REGULAR,
        nullable=False,
    )

    auditorium: Mapped["Auditorium"] = relationship(back_populates="seats")
    reservation_seats: Mapped[list["ReservationSeat"]] = relationship(back_populates="seat")


class Showtime(Base):
    __tablename__ = "showtimes"
    __table_args__ = (
        CheckConstraint("end_time > start_time", name="ck_showtime_end_after_start"),
        CheckConstraint("base_price >= 0", name="ck_showtime_price_non_negative"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    movie_id: Mapped[int] = mapped_column(
        ForeignKey("movies.id", ondelete="CASCADE"),
        nullable=False,
    )
    auditorium_id: Mapped[int] = mapped_column(
        ForeignKey("auditoriums.id", ondelete="CASCADE"),
        nullable=False,
    )
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    base_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)

    movie: Mapped["Movie"] = relationship(back_populates="showtimes")
    auditorium: Mapped["Auditorium"] = relationship(back_populates="showtimes")
    reservations: Mapped[list["Reservation"]] = relationship(back_populates="showtime")
    reservation_seats: Mapped[list["ReservationSeat"]] = relationship(back_populates="showtime")