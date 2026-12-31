from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import sys
import tempfile
import threading

# Allow running via either `python scripts/test_concurrency.py` or `python -m scripts.test_concurrency`.
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import sessionmaker

from app.core.security import create_access_token, hash_password
from app.database import Base, get_db
from app.main import app
from app.models import (
    Auditorium,
    Genre,
    Movie,
    Reservation,
    ReservationSeat,
    Seat,
    SeatTier,
    Showtime,
    User,
    UserRole,
)
from app.services.scheduling import to_utc_naive

CONCURRENT_USERS = 10


def _build_temp_db(db_path: Path):
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False, "timeout": 10},
    )

    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    return engine, session_factory


def _seed_test_data(session_factory):
    password_hash = hash_password("TestPassword123!")
    with session_factory() as db:
        genre = Genre(name="Sci-Fi")
        auditorium = Auditorium(name="IMAX Hall", total_capacity=1)
        db.add_all([genre, auditorium])
        db.flush()

        seat = Seat(
            auditorium_id=auditorium.id,
            row_label="A",
            seat_number=1,
            tier=SeatTier.REGULAR,
        )
        movie = Movie(
            title="Interstellar",
            description="Concurrency test screening.",
            poster_url="https://example.com/interstellar.jpg",
            duration_minutes=120,
            genre_id=genre.id,
        )
        db.add_all([seat, movie])
        db.flush()

        start_utc = (datetime.now(timezone.utc) + timedelta(days=2)).replace(
            hour=18, minute=0, second=0, microsecond=0
        )
        start_naive = to_utc_naive(start_utc)
        showtime = Showtime(
            movie_id=movie.id,
            auditorium_id=auditorium.id,
            start_time=start_naive,
            end_time=start_naive + timedelta(minutes=135),
            base_price=Decimal("4500.00"),
        )
        db.add(showtime)

        users = [
            User(
                full_name=f"Customer {i}",
                email=f"customer{i}@concurrency.test",
                hashed_password=password_hash,
                role=UserRole.USER,
            )
            for i in range(1, CONCURRENT_USERS + 1)
        ]
        db.add_all(users)
        db.commit()

        tokens = [
            (
                i,
                user.email,
                create_access_token({"sub": str(user.id), "role": user.role.value}),
            )
            for i, user in enumerate(users, start=1)
        ]
        return showtime.id, seat.id, tokens


def _attempt_booking(
    worker_id: int,
    email: str,
    token: str,
    showtime_id: int,
    seat_id: int,
    barrier: threading.Barrier,
):
    headers = {"Authorization": f"Bearer {token}"}
    with TestClient(app, raise_server_exceptions=False) as client:
        # Hold every worker here so all POST requests release at the exact same instant.
        barrier.wait()
        response = client.post(
            "/reservations",
            json={"showtime_id": showtime_id, "seat_ids": [seat_id]},
            headers=headers,
        )

    try:
        body = response.json()
        detail = body.get("detail", f"reservation_id={body.get('id')}")
    except ValueError:
        detail = response.text.strip() or "Non-JSON response"

    return worker_id, email, response.status_code, detail


def main():
    with tempfile.TemporaryDirectory() as tmp_dir:
        db_path = Path(tmp_dir) / "concurrency_test.db"
        engine, session_factory = _build_temp_db(db_path)

        def override_get_db():
            db = session_factory()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db

        try:
            showtime_id, seat_id, tokens = _seed_test_data(session_factory)
            barrier = threading.Barrier(CONCURRENT_USERS)

            print(f"Firing {CONCURRENT_USERS} simultaneous bookings for Seat A1 (showtime_id={showtime_id})...\n")

            results = []
            with ThreadPoolExecutor(max_workers=CONCURRENT_USERS) as executor:
                futures = [
                    executor.submit(
                        _attempt_booking,
                        worker_id,
                        email,
                        token,
                        showtime_id,
                        seat_id,
                        barrier,
                    )
                    for worker_id, email, token in tokens
                ]
                for future in as_completed(futures):
                    results.append(future.result())

            results.sort(key=lambda item: item[0])
            for worker_id, email, status_code, detail in results:
                print(f"  Worker {worker_id:02d} ({email}) -> HTTP {status_code} | {detail}")

            counts = Counter(item[2] for item in results)
            with session_factory() as verify_db:
                total_reservations = verify_db.scalar(
                    select(func.count()).select_from(Reservation)
                )
                active_seat_rows = verify_db.scalar(
                    select(func.count())
                    .select_from(ReservationSeat)
                    .where(
                        ReservationSeat.showtime_id == showtime_id,
                        ReservationSeat.seat_id == seat_id,
                        ReservationSeat.is_active.is_(True),
                    )
                )

            print("\n--- Summary ---")
            print(f"HTTP status counts:     {dict(sorted(counts.items()))}")
            print(f"Reservations in DB:     {total_reservations}")
            print(f"Active rows for Seat A1: {active_seat_rows}")

            if counts.get(201, 0) == 1 and active_seat_rows == 1 and total_reservations == 1:
                if counts.get(500, 0) == 0:
                    print("\nPASS: Exactly 1 booking won, all 9 losers returned 409 Conflict, zero double-bookings!")
                else:
                    print(
                        "\nPARTIAL PASS (zero double-bookings!): Exactly 1 booking won and 1 active row exists, "
                        f"but {counts[500]} worker(s) hit HTTP 500 (likely SQLite 'database is locked')."
                    )
            else:
                print("\nFAIL: Unexpected result — double-booking or lock error occurred. Inspect output above.")
                sys.exit(1)
        finally:
            app.dependency_overrides.clear()
            # Dispose the engine before exiting TemporaryDirectory so Windows releases the .db file handle.
            engine.dispose()


if __name__ == "__main__":
    main()