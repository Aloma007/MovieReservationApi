from fastapi import APIRouter, Depends, Path, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import require_admin
from app.database import get_db
from app.models import User
from app.schemas.tmdb import TMDBImportResponse, TMDBSearchResult
from app.services.tmdb import import_tmdb_movie, search_tmdb_movies

router = APIRouter(prefix="/admin/tmdb", tags=["Admin"])


@router.get("/search", response_model=list[TMDBSearchResult])
def search_movies_on_tmdb(
    query: str = Query(min_length=1, max_length=100, description="Movie title to search on TMDB."),
    page: int = Query(default=1, ge=1, le=500),
    current_admin: User = Depends(require_admin),
):
    return search_tmdb_movies(query=query, page=page)


@router.post(
    "/import/{tmdb_id}",
    response_model=TMDBImportResponse,
    status_code=status.HTTP_201_CREATED,
)
def import_movie_from_tmdb(
    tmdb_id: int = Path(gt=0, description="Numeric movie ID returned by TMDB."),
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_admin),
):
    return import_tmdb_movie(db=db, tmdb_id=tmdb_id)