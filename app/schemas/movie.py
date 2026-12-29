from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models import Movie, Showtime
from app.schemas.theater import ShowtimeResponse, build_showtime_response


class GenreCreate(BaseModel):
    name: str = Field(min_length=2, max_length=60)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Genre name must be at least 2 characters.")
        return cleaned


class GenreResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


class MovieCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1)
    poster_url: str | None = Field(default=None, max_length=500)
    duration_minutes: int = Field(gt=0, le=600)
    genre_id: int

    @field_validator("title", "description")
    @classmethod
    def clean_required_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("poster_url")
    @classmethod
    def validate_poster_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if not cleaned.startswith(("http://", "https://")):
            raise ValueError("Poster URL must start with http:// or https://")
        return cleaned


class MovieUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, min_length=1)
    poster_url: str | None = Field(default=None, max_length=500)
    duration_minutes: int | None = Field(default=None, gt=0, le=600)
    genre_id: int | None = None

    @field_validator("title", "description")
    @classmethod
    def clean_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("poster_url")
    @classmethod
    def validate_poster_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if not cleaned.startswith(("http://", "https://")):
            raise ValueError("Poster URL must start with http:// or https://")
        return cleaned


class MovieResponse(BaseModel):
    id: int
    title: str
    description: str
    poster_url: str | None
    duration_minutes: int
    genre_id: int
    genre_name: str


class MovieWithShowtimes(MovieResponse):
    showtimes: list[ShowtimeResponse]


def build_movie_response(movie: Movie) -> MovieResponse:
    return MovieResponse(
        id=movie.id,
        title=movie.title,
        description=movie.description,
        poster_url=movie.poster_url,
        duration_minutes=movie.duration_minutes,
        genre_id=movie.genre_id,
        genre_name=movie.genre.name,
    )


def build_movie_with_showtimes(
    movie: Movie,
    showtimes: list[Showtime],
) -> MovieWithShowtimes:
    return MovieWithShowtimes(
        id=movie.id,
        title=movie.title,
        description=movie.description,
        poster_url=movie.poster_url,
        duration_minutes=movie.duration_minutes,
        genre_id=movie.genre_id,
        genre_name=movie.genre.name,
        showtimes=[build_showtime_response(st) for st in showtimes],
    )