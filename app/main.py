from fastapi import FastAPI

from app import models  # noqa: F401
from app.database import Base, engine
from app.routers import admin, auth, movies, reservations, showtimes, tmdb

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Movie Reservation System API",
    description="Backend API for a multiplex cinema with seat reservations, scheduling, and admin reporting.",
    version="1.0.0",
)

app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(tmdb.router)
app.include_router(movies.genres_router)
app.include_router(movies.router)
app.include_router(showtimes.auditoriums_router)
app.include_router(showtimes.router)
app.include_router(reservations.router)


@app.get("/health", tags=["System"])
def health_check():
    return {"status": "ok"}