from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security import create_access_token, hash_password
from app.database import Base, get_db
from app.main import app
from app.models import Auditorium, Genre, Movie, Seat, SeatTier, User, UserRole

# In-memory SQLite with StaticPool keeps every test isolated and leaves movie_reservation.db untouched.
TEST_DATABASE_URL = "sqlite://"

test_engine = create_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)


@event.listens_for(test_engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


TestingSessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=test_engine,
)

# Hash once at module load so tests run quickly without repeated bcrypt work.
ADMIN_PASSWORD = "AdminPassword123!"
USER_PASSWORD = "UserPassword123!"
ADMIN_HASH = hash_password(ADMIN_PASSWORD)
USER_HASH = hash_password(USER_PASSWORD)


@pytest.fixture()
def db_session():
    Base.metadata.create_all(bind=test_engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=test_engine)


@pytest.fixture()
def client(db_session):
    def override_get_db():
        session = TestingSessionLocal()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def admin_user(db_session) -> User:
    user = User(
        full_name="Test Admin",
        email="admin@testcinema.com",
        hashed_password=ADMIN_HASH,
        role=UserRole.ADMIN,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture()
def regular_user(db_session) -> User:
    user = User(
        full_name="Test Customer",
        email="customer@testcinema.com",
        hashed_password=USER_HASH,
        role=UserRole.USER,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture()
def second_user(db_session) -> User:
    user = User(
        full_name="Other Customer",
        email="other@testcinema.com",
        hashed_password=USER_HASH,
        role=UserRole.USER,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


def auth_headers_for(user: User) -> dict[str, str]:
    token = create_access_token({"sub": str(user.id), "role": user.role.value})
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def admin_headers(admin_user: User) -> dict[str, str]:
    return auth_headers_for(admin_user)


@pytest.fixture()
def user_headers(regular_user: User) -> dict[str, str]:
    return auth_headers_for(regular_user)


@pytest.fixture()
def second_user_headers(second_user: User) -> dict[str, str]:
    return auth_headers_for(second_user)


@pytest.fixture()
def future_start_utc() -> datetime:
    # Fixed at 18:00 UTC two days ahead so date-filter tests never straddle midnight.
    return (datetime.now(timezone.utc) + timedelta(days=2)).replace(
        hour=18, minute=0, second=0, microsecond=0
    )


@pytest.fixture()
def seed_catalog(db_session):
    genre = Genre(name="Sci-Fi")
    screen_1 = Auditorium(name="Screen 1", total_capacity=4)
    imax_hall = Auditorium(name="IMAX Hall", total_capacity=4)
    db_session.add_all([genre, screen_1, imax_hall])
    db_session.flush()

    def build_four_seats(auditorium_id: int) -> list[Seat]:
        return [
            Seat(auditorium_id=auditorium_id, row_label="A", seat_number=1, tier=SeatTier.REGULAR),
            Seat(auditorium_id=auditorium_id, row_label="A", seat_number=2, tier=SeatTier.REGULAR),
            Seat(auditorium_id=auditorium_id, row_label="B", seat_number=1, tier=SeatTier.VIP),
            Seat(auditorium_id=auditorium_id, row_label="B", seat_number=2, tier=SeatTier.VIP),
        ]

    screen_1_seats = build_four_seats(screen_1.id)
    imax_seats = build_four_seats(imax_hall.id)
    db_session.add_all(screen_1_seats + imax_seats)

    movie = Movie(
        title="Dune: Part Two",
        description="Paul Atreides unites with the Fremen.",
        poster_url="https://example.com/dune-2.jpg",
        duration_minutes=120,
        genre_id=genre.id,
    )
    db_session.add(movie)
    db_session.commit()

    for obj in [genre, screen_1, imax_hall, movie, *screen_1_seats, *imax_seats]:
        db_session.refresh(obj)

    return {
        "genre": genre,
        "screen_1": screen_1,
        "imax_hall": imax_hall,
        "screen_1_seats": screen_1_seats,
        "imax_seats": imax_seats,
        "movie": movie,
    }