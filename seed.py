from sqlalchemy import select

from app import models  # noqa: F401
from app.core.config import settings
from app.core.security import hash_password
from app.database import Base, SessionLocal, engine
from app.models import Auditorium, Genre, Seat, SeatTier, User, UserRole

DEFAULT_GENRES = [
    "Action",
    "Animation",
    "Comedy",
    "Drama",
    "Horror",
    "Sci-Fi",
    "Thriller",
]

DEFAULT_AUDITORIUMS = [
    {
        "name": "Screen 1",
        "rows": ["A", "B", "C", "D"],
        "seats_per_row": 10,
        "vip_rows": {"D"},
    },
    {
        "name": "IMAX Hall",
        "rows": ["A", "B", "C", "D", "E", "F"],
        "seats_per_row": 10,
        "vip_rows": {"E", "F"},
    },
]


def seed_admin(db) -> None:
    email = settings.seed_admin_email.lower()
    existing_admin = db.scalar(select(User).where(User.email == email))
    if existing_admin:
        print(f"Admin already exists: {email}")
        return

    admin = User(
        full_name=settings.seed_admin_name,
        email=email,
        hashed_password=hash_password(settings.seed_admin_password),
        role=UserRole.ADMIN,
    )
    db.add(admin)
    print(f"Created admin account: {email}")


def seed_genres(db) -> None:
    created = 0
    for name in DEFAULT_GENRES:
        exists = db.scalar(select(Genre).where(Genre.name == name))
        if not exists:
            db.add(Genre(name=name))
            created += 1
    print(f"Genres added: {created}")


def seed_auditoriums_and_seats(db) -> None:
    for config in DEFAULT_AUDITORIUMS:
        auditorium = db.scalar(
            select(Auditorium).where(Auditorium.name == config["name"])
        )
        if auditorium:
            print(f"Auditorium already exists: {config['name']}")
            continue

        total_capacity = len(config["rows"]) * config["seats_per_row"]
        auditorium = Auditorium(
            name=config["name"],
            total_capacity=total_capacity,
        )
        db.add(auditorium)
        db.flush()  # Assigns auditorium.id inside the transaction before creating seats

        seats = []
        for row in config["rows"]:
            tier = SeatTier.VIP if row in config["vip_rows"] else SeatTier.REGULAR
            for number in range(1, config["seats_per_row"] + 1):
                seats.append(
                    Seat(
                        auditorium_id=auditorium.id,
                        row_label=row,
                        seat_number=number,
                        tier=tier,
                    )
                )
        db.add_all(seats)
        print(f"Created {config['name']} with {len(seats)} seats")


def main() -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_admin(db)
        seed_genres(db)
        seed_auditoriums_and_seats(db)
        db.commit()
        print("Seeding complete!")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()