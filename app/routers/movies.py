from datetime import date, datetime, time, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.dependencies import require_admin
from app.database import get_db
from app.models import Genre, Movie, Reservation, Showtime, User
from app.schemas.movie import (
    GenreCreate,
    GenreResponse,
    MovieCreate,
    MovieResponse,
    MovieUpdate,
    MovieWithShowtimes,
    build_movie_response,
    build_movie_with_showtimes,
)
from app.services.scheduling import to_utc_naive

genres_router = APIRouter(prefix="/genres", tags=["Genres"])
router = APIRouter(prefix="/movies", tags=["Movies"])


@genres_router.get("", response_model=list[GenreResponse])
def list_genres(db: Session = Depends(get_db)):
    return list(db.scalars(select(Genre).order_by(Genre.name)))


@genres_router.post("", response_model=GenreResponse, status_code=status.HTTP_201_CREATED)
def create_genre(
    payload: GenreCreate,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_admin),
):
    existing = db.scalar(
        select(Genre).where(func.lower(Genre.name) == payload.name.lower())
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Genre already exists.",
        )

    genre = Genre(name=payload.name)
    db.add(genre)
    db.commit()
    db.refresh(genre)
    return genre


@router.get("", response_model=list[MovieWithShowtimes])
def list_movies(
    show_date: date | None = Query(
        default=None,
        description="Filter to movies playing on this UTC date (YYYY-MM-DD).",
    ),
    genre_id: int | None = Query(default=None),
    search: str | None = Query(default=None, description="Search by movie title."),
    db: Session = Depends(get_db),
):
    stmt = (
        select(Movie)
        .options(
            selectinload(Movie.genre),
            selectinload(Movie.showtimes).selectinload(Showtime.auditorium),
        )
        .order_by(Movie.title)
    )

    if genre_id is not None:
        stmt = stmt.where(Movie.genre_id == genre_id)

    if search is not None and search.strip():
        stmt = stmt.where(Movie.title.ilike(f"%{search.strip()}%"))

    day_start = None
    day_end = None
    if show_date is not None:
        day_start = datetime.combine(show_date, time.min)
        day_end = day_start + timedelta(days=1)
        stmt = stmt.where(
            Movie.showtimes.any(
                (Showtime.start_time >= day_start) & (Showtime.start_time < day_end)
            )
        )

    movies = list(db.scalars(stmt).all())
    results: list[MovieWithShowtimes] = []
    for movie in movies:
        showtimes = movie.showtimes
        if day_start is not None and day_end is not None:
            showtimes = [
                st
                for st in showtimes
                if day_start <= to_utc_naive(st.start_time) < day_end
            ]
        showtimes = sorted(showtimes, key=lambda st: to_utc_naive(st.start_time))
        results.append(build_movie_with_showtimes(movie, showtimes))
    return results


@router.get("/{movie_id}", response_model=MovieWithShowtimes)
def get_movie(movie_id: int, db: Session = Depends(get_db)):
    movie = db.scalar(
        select(Movie)
        .options(
            selectinload(Movie.genre),
            selectinload(Movie.showtimes).selectinload(Showtime.auditorium),
        )
        .where(Movie.id == movie_id)
    )
    if movie is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Movie not found.",
        )

    showtimes = sorted(movie.showtimes, key=lambda st: to_utc_naive(st.start_time))
    return build_movie_with_showtimes(movie, showtimes)


@router.post("", response_model=MovieResponse, status_code=status.HTTP_201_CREATED)
def create_movie(
    payload: MovieCreate,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_admin),
):
    genre = db.get(Genre, payload.genre_id)
    if genre is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Genre not found.",
        )

    movie = Movie(**payload.model_dump())
    db.add(movie)
    db.commit()
    db.refresh(movie)
    return build_movie_response(movie)


@router.patch("/{movie_id}", response_model=MovieResponse)
def update_movie(
    movie_id: int,
    payload: MovieUpdate,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_admin),
):
    movie = db.get(Movie, movie_id)
    if movie is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Movie not found.",
        )

    updates = payload.model_dump(exclude_unset=True)
    for field in ("title", "description", "duration_minutes", "genre_id"):
        if field in updates and updates[field] is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"{field} cannot be null.",
            )

    if "genre_id" in updates:
        genre = db.get(Genre, updates["genre_id"])
        if genre is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Genre not found.",
            )

    for key, value in updates.items():
        setattr(movie, key, value)

    db.commit()
    db.refresh(movie)
    return build_movie_response(movie)


@router.delete("/{movie_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_movie(
    movie_id: int,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_admin),
):
    movie = db.get(Movie, movie_id)
    if movie is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Movie not found.",
        )

    has_reservations = db.scalar(
        select(Reservation.id)
        .join(Showtime, Reservation.showtime_id == Showtime.id)
        .where(Showtime.movie_id == movie_id)
        .limit(1)
    )
    if has_reservations is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete a movie that has existing reservations.",
        )

    db.delete(movie)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)