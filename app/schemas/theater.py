from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models import Showtime
from app.services.scheduling import to_utc_aware


class AuditoriumResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    total_capacity: int


class ShowtimeCreate(BaseModel):
    movie_id: int
    auditorium_id: int
    start_time: datetime
    base_price: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    cleanup_buffer_minutes: int = Field(default=15, ge=0, le=60)


class ShowtimeResponse(BaseModel):
    id: int
    movie_id: int
    movie_title: str
    auditorium_id: int
    auditorium_name: str
    start_time: datetime
    end_time: datetime
    base_price: Decimal


def build_showtime_response(showtime: Showtime) -> ShowtimeResponse:
    return ShowtimeResponse(
        id=showtime.id,
        movie_id=showtime.movie_id,
        movie_title=showtime.movie.title,
        auditorium_id=showtime.auditorium_id,
        auditorium_name=showtime.auditorium.name,
        start_time=to_utc_aware(showtime.start_time),
        end_time=to_utc_aware(showtime.end_time),
        base_price=showtime.base_price,
    )