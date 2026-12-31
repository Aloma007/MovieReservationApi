# Movie Reservation System API

[![CI](https://github.com/Aloma007/MovieReservationApi/actions/workflows/ci.yml/badge.svg)](https://github.com/Aloma007/MovieReservationApi/actions/workflows/ci.yml)


A backend RESTful API for a multiplex cinema built with **FastAPI**, **SQLAlchemy (SQLite)**, and **Python**. Supports JWT authentication with role-based access control, overlap-free showtime scheduling, live seat availability with tier-based pricing, anti-overbooking reservations, upcoming-only cancellations, and admin revenue/occupancy reporting.

## Features

- **Authentication & RBAC:** User signup (with bcrypt password hashing and role-injection protection), JWT login, profile lookup, and admin-only routes with user promotion.
- **Catalog & Scheduling:** Genre and movie CRUD, filtering by date/genre/search, and auditorium management. Showtime end times are calculated automatically from movie runtime plus cleanup buffer, with overlap protection per auditorium (simultaneous screenings in different halls are allowed).
- **Live Seat Map & Tier Pricing:** Real-time availability endpoint returning every seat's row, number, tier (`regular` vs. `vip`), and calculated price (`1.5×` multiplier for VIP seats using exact `Decimal` math, frozen at booking time).
- **Anti-Overbooking Reservations:** Pre-check validation naming already-taken seats plus database-level protection via a partial unique index (`uq_active_showtime_seat` on `(showtime_id, seat_id)` where `is_active = True`) with transaction rollback on `IntegrityError`.
- **Upcoming-Only Cancellations:** Customers (or admins) can cancel reservations before showtime start time. Cancelled bookings remain recorded for history while releasing seats back into the live seat map and excluding them from revenue totals.
- **Admin Oversight & Reports:** Filterable reservation listings and grouped SQL summary reports breaking down total revenue, seats sold, and occupancy percentages overall, by movie, and by showtime.
- **Deletion Guards:** Prevents deleting movies or showtimes that already have reservations.

## Tech Stack

- **Framework:** FastAPI & Uvicorn
- **Database & ORM:** SQLite & SQLAlchemy (8 tables: `users`, `genres`, `movies`, `auditoriums`, `seats`, `showtimes`, `reservations`, `reservation_seats`)
- **Validation & Auth:** Pydantic, PyJWT, Bcrypt
- **Testing:** Pytest & FastAPI `TestClient` (isolated in-memory SQLite database)

## Project Structure

```text
MovieReservationApi/
├── app/
│   ├── core/          # Config, security (JWT/bcrypt), auth dependencies
│   ├── models/        # SQLAlchemy ORM models & partial unique index
│   ├── routers/       # API route handlers (auth, admin, movies, showtimes, reservations)
│   ├── schemas/       # Pydantic request/response schemas
│   ├── services/      # Scheduling overlap & reservation transaction logic
│   ├── database.py    # Engine, session factory, Base
│   └── main.py        # FastAPI app entrypoint & router registration
├── tests/
│   ├── conftest.py
│   ├── test_auth_and_admin.py
│   ├── test_movies_and_showtimes.py
│   └── test_reservations_and_reports.py
├── .env.example
├── requirements.txt
└── seed.py
```

## Getting Started

1. **Clone the repository**
   ```bash
   git clone [https://github.com/Aloma007/MovieReservationApi.git](https://github.com/Aloma007/MovieReservationApi.git)
   cd MovieReservationApi
   ```

2. **Create and activate a virtual environment**
   ```powershell
   # Windows (PowerShell)
   python -m venv venv
   venv\Scripts\Activate.ps1
   ```
   ```bash
   # macOS / Linux
   python3 -m venv venv
   source venv/bin/activate
   ```

3. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Configure environment variables**
   Copy `.env.example` to `.env` and fill in your values:
   ```env
   SECRET_KEY=replace_with_a_generated_hex_secret_key
   ALGORITHM=HS256
   ACCESS_TOKEN_EXPIRE_MINUTES=60

   SEED_ADMIN_NAME=Cinema Admin
   SEED_ADMIN_EMAIL=admin@cinema.com
   SEED_ADMIN_PASSWORD=ChangeMe123!
   ```

5. **Run the API and seed initial data**
   Start the server once to create the database tables, then run the seed script (or run `python seed.py` to populate the admin account, auditoriums, and seats):
   ```bash
   uvicorn app.main:app --reload
   python seed.py
   ```
   Open interactive Swagger documentation at **`http://127.0.0.1:8000/docs`**.

## API Endpoints

| Group | Method & Path | Access | Description |
| :--- | :--- | :--- | :--- |
| **System** | `GET /health` | Public | Health check |
| **Auth** | `POST /auth/signup` | Public | Register a new regular user |
| **Auth** | `POST /auth/login` | Public | Authenticate and receive a JWT access token |
| **Auth** | `GET /auth/me` | Auth | Get current authenticated user profile |
| **Genres** | `GET /genres` | Public | List genres |
| **Genres** | `POST /genres` | Admin | Create a genre |
| **Movies** | `GET /movies` | Public | List movies (filters: `show_date`, `genre_id`, `search`) |
| **Movies** | `GET /movies/{movie_id}` | Public | Get movie details |
| **Movies** | `POST /movies` | Admin | Create a movie |
| **Movies** | `PATCH /movies/{movie_id}` | Admin | Update a movie |
| **Movies** | `DELETE /movies/{movie_id}` | Admin | Delete a movie (blocked if reservations exist) |
| **Auditoriums** | `GET /auditoriums` | Public | List auditoriums |
| **Showtimes** | `GET /showtimes` | Public | List showtimes (filters: `show_date`, `movie_id`, `auditorium_id`) |
| **Showtimes** | `GET /showtimes/{showtime_id}` | Public | Get showtime details |
| **Showtimes** | `GET /showtimes/{showtime_id}/seats` | Public | Live seat map with tiers, pricing, and availability |
| **Showtimes** | `POST /showtimes` | Admin | Schedule a showtime (with overlap protection) |
| **Showtimes** | `DELETE /showtimes/{showtime_id}` | Admin | Delete a showtime (blocked if reservations exist) |
| **Reservations** | `POST /reservations` | Auth | Book one or more seats for an upcoming showtime |
| **Reservations** | `GET /reservations/me` | Auth | List current user's reservations |
| **Reservations** | `GET /reservations/{reservation_id}` | Owner/Admin | View a specific reservation |
| **Reservations** | `PATCH /reservations/{reservation_id}/cancel` | Owner/Admin | Cancel an upcoming reservation and release seats |
| **Admin** | `GET /admin/users` | Admin | List all users |
| **Admin** | `PATCH /admin/users/{user_id}/promote` | Admin | Promote a user to admin |
| **Admin** | `GET /admin/reservations` | Admin | List reservations (filters: `status`, `showtime_id`, `movie_id`) |
| **Admin** | `GET /admin/reports/summary` | Admin | Revenue, seats sold, and occupancy report |
| **TMDB** | `GET /admin/tmdb/search` | Admin | Search movies on TMDB by title |
| **TMDB** | `POST /admin/tmdb/import/{tmdb_id}` | Admin | Import movie details, runtime, poster, and genre from TMDB |

## Running Tests

To verify race-condition protection under simultaneous requests:

```bash
python scripts/test_concurrency.py

Tests run against an isolated in-memory SQLite database so your local `movie_reservation.db` is never modified:


Currently includes **24 passing tests** covering authentication, RBAC, user promotion, movie/genre CRUD, showtime overlap rules, VIP seat pricing, double-booking prevention (API and DB partial unique index), ownership checks, cancellation lifecycles, and admin summary calculations.

## Attribution

This product uses the TMDB API but is not endorsed or certified by TMDB.