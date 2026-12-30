import os

import httpx
from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import config
from app.models import Genre, Movie
from app.schemas.tmdb import TMDBImportResponse, TMDBSearchResult

TMDB_BASE_URL = "https://api.themoviedb.org/3"
TMDB_IMAGE_BASE_URL = "https://image.tmdb.org/t/p/w500"


def _get_tmdb_token() -> str:
    # Works whether config.py uses a `settings` object or module-level variables.
    if hasattr(config, "settings"):
        token = getattr(config.settings, "TMDB_READ_ACCESS_TOKEN", "")
    else:
        token = getattr(config, "TMDB_READ_ACCESS_TOKEN", "")
    return (token or os.getenv("TMDB_READ_ACCESS_TOKEN", "")).strip()


def _request_tmdb(path: str, params: dict | None = None) -> dict:
    token = _get_tmdb_token()
    if not token:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="TMDB_READ_ACCESS_TOKEN is not configured in .env.",
        )

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }

    try:
        with httpx.Client(base_url=TMDB_BASE_URL, headers=headers, timeout=10.0) as client:
            response = client.get(path, params=params)
    except httpx.TimeoutException:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="TMDB API request timed out. Please try again.",
        )
    except httpx.RequestError:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not connect to TMDB API. Check your internet connection.",
        )

    if response.status_code == 401:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="TMDB authentication failed. Verify your TMDB_READ_ACCESS_TOKEN in .env.",
        )
    if response.status_code == 404:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Movie not found on TMDB.",
        )
    if response.status_code >= 400:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"TMDB API returned an unexpected error ({response.status_code}).",
        )

    return response.json()


def _build_poster_url(poster_path: str | None) -> str | None:
    if not poster_path:
        return None
    return f"{TMDB_IMAGE_BASE_URL}{poster_path}"


def search_tmdb_movies(query: str, page: int = 1) -> list[TMDBSearchResult]:
    data = _request_tmdb(
        "/search/movie",
        params={
            "query": query,
            "include_adult": "false",
            "language": "en-US",
            "page": page,
        },
    )
    results = data.get("results", [])
    return [
        TMDBSearchResult(
            tmdb_id=item["id"],
            title=item.get("title") or "Untitled",
            overview=(item.get("overview") or "").strip(),
            release_date=item.get("release_date") or None,
            poster_url=_build_poster_url(item.get("poster_path")),
        )
        for item in results
    ]


def import_tmdb_movie(db: Session, tmdb_id: int) -> TMDBImportResponse:
    data = _request_tmdb(f"/movie/{tmdb_id}", params={"language": "en-US"})

    title = (data.get("title") or "").strip()
    if not title:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="TMDB returned a movie without a title.",
        )

    existing = db.scalar(
        select(Movie).where(func.lower(Movie.title) == title.lower())
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Movie '{existing.title}' already exists in the catalog (id={existing.id}).",
        )

    runtime = data.get("runtime")
    if not isinstance(runtime, int) or runtime <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This TMDB title does not have a valid runtime yet, so it cannot be scheduled.",
        )

    tmdb_genres = data.get("genres") or []
    genre_name = ((tmdb_genres[0].get("name") or "").strip() if tmdb_genres else "") or "General"

    genre = db.scalar(
        select(Genre).where(func.lower(Genre.name) == genre_name.lower())
    )
    if genre is None:
        genre = Genre(name=genre_name)
        db.add(genre)
        db.flush()

    description = (data.get("overview") or "").strip() or "No description available."
    poster_url = _build_poster_url(data.get("poster_path")) or ""

    movie = Movie(
        title=title,
        description=description,
        poster_url=poster_url,
        duration_minutes=runtime,
        genre_id=genre.id,
    )
    db.add(movie)
    db.commit()
    db.refresh(movie)

    return TMDBImportResponse(
        id=movie.id,
        tmdb_id=tmdb_id,
        title=movie.title,
        description=movie.description,
        poster_url=movie.poster_url,
        duration_minutes=movie.duration_minutes,
        genre_id=genre.id,
        genre_name=genre.name,
    )