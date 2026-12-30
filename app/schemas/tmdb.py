from pydantic import BaseModel


class TMDBSearchResult(BaseModel):
    tmdb_id: int
    title: str
    overview: str
    release_date: str | None = None
    poster_url: str | None = None


class TMDBImportResponse(BaseModel):
    id: int
    tmdb_id: int
    title: str
    description: str
    poster_url: str
    duration_minutes: int
    genre_id: int
    genre_name: str