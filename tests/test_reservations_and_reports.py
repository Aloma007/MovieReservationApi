from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError

from app.models import Reservation, ReservationSeat, ReservationStatus, Showtime
from app.services.scheduling import to_utc_naive


def _create_showtime(client, admin_headers, movie_id, auditorium_id, start_time, base_price):
    res = client.post(
        "/showtimes",
        json={
            "movie_id": movie_id,
            "auditorium_id": auditorium_id,
            "start_time": start_time.isoformat(),
            "base_price": base_price,
            "cleanup_buffer_minutes": 15,
        },
        headers=admin_headers,
    )
    assert res.status_code == 201
    return res.json()["id"]


def test_seat_map_pricing_and_counts(client, seed_catalog, admin_headers, future_start_utc):
    st_id = _create_showtime(
        client, admin_headers, seed_catalog["movie"].id, seed_catalog["imax_hall"].id, future_start_utc, "4000.00"
    )
    res = client.get(f"/showtimes/{st_id}/seats")
    assert res.status_code == 200
    data = res.json()
    assert data["total_capacity"] == 4
    assert data["reserved_count"] == 0
    assert data["available_count"] == 4

    prices = {s["label"]: (s["tier"], s["price"]) for s in data["seats"]}
    assert prices["A1"] == ("regular", "4000.00")
    assert prices["B1"] == ("vip", "6000.00")


def test_book_seats_and_prevent_double_booking(
    client, seed_catalog, admin_headers, user_headers, future_start_utc
):
    st_id = _create_showtime(
        client, admin_headers, seed_catalog["movie"].id, seed_catalog["imax_hall"].id, future_start_utc, "4000.00"
    )
    reg_seat = seed_catalog["imax_seats"][0]  # A1 regular
    vip_seat = seed_catalog["imax_seats"][2]  # B1 vip

    book_res = client.post(
        "/reservations",
        json={"showtime_id": st_id, "seat_ids": [reg_seat.id, vip_seat.id]},
        headers=user_headers,
    )
    assert book_res.status_code == 201
    booking = book_res.json()
    assert booking["status"] == "confirmed"
    assert booking["total_price"] == "10000.00"

    # Re-booking same seats -> 409 naming the exact seat labels.
    dup_res = client.post(
        "/reservations",
        json={"showtime_id": st_id, "seat_ids": [reg_seat.id, vip_seat.id]},
        headers=user_headers,
    )
    assert dup_res.status_code == 409
    assert "A1" in dup_res.json()["detail"]
    assert "B1" in dup_res.json()["detail"]

    seat_map = client.get(f"/showtimes/{st_id}/seats").json()
    assert seat_map["reserved_count"] == 2
    assert seat_map["available_count"] == 2


def test_booking_validation_edge_cases(client, seed_catalog, admin_headers, user_headers, future_start_utc):
    st_id = _create_showtime(
        client, admin_headers, seed_catalog["movie"].id, seed_catalog["imax_hall"].id, future_start_utc, "4000.00"
    )
    imax_seat = seed_catalog["imax_seats"][0]
    wrong_hall_seat = seed_catalog["screen_1_seats"][0]

    # Duplicate seat IDs in the same request -> 422.
    assert (
        client.post(
            "/reservations",
            json={"showtime_id": st_id, "seat_ids": [imax_seat.id, imax_seat.id]},
            headers=user_headers,
        ).status_code
        == 422
    )

    # Seat belonging to a different auditorium -> 400.
    assert (
        client.post(
            "/reservations",
            json={"showtime_id": st_id, "seat_ids": [wrong_hall_seat.id]},
            headers=user_headers,
        ).status_code
        == 400
    )


def test_past_showtime_blocks_booking_and_cancellation(db_session, client, seed_catalog, regular_user, user_headers):
    past_start = to_utc_naive(datetime.now(timezone.utc) - timedelta(hours=3))
    past_st = Showtime(
        movie_id=seed_catalog["movie"].id,
        auditorium_id=seed_catalog["imax_hall"].id,
        start_time=past_start,
        end_time=past_start + timedelta(minutes=135),
        base_price=Decimal("4000.00"),
    )
    db_session.add(past_st)
    db_session.flush()

    res_record = Reservation(
        user_id=regular_user.id,
        showtime_id=past_st.id,
        status=ReservationStatus.CONFIRMED,
        total_price=Decimal("4000.00"),
    )
    db_session.add(res_record)
    db_session.flush()
    db_session.add(
        ReservationSeat(
            reservation_id=res_record.id,
            showtime_id=past_st.id,
            seat_id=seed_catalog["imax_seats"][0].id,
            seat_price=Decimal("4000.00"),
            is_active=True,
        )
    )
    db_session.commit()

    # Cannot book a showtime that already started.
    assert (
        client.post(
            "/reservations",
            json={"showtime_id": past_st.id, "seat_ids": [seed_catalog["imax_seats"][1].id]},
            headers=user_headers,
        ).status_code
        == 400
    )

    # Cannot cancel a booking for a showtime that already started.
    assert (
        client.patch(f"/reservations/{res_record.id}/cancel", headers=user_headers).status_code
        == 400
    )


def test_partial_unique_index_blocks_duplicate_active_seat(
    db_session, seed_catalog, regular_user, second_user, future_start_utc
):
    start_naive = to_utc_naive(future_start_utc)
    st = Showtime(
        movie_id=seed_catalog["movie"].id,
        auditorium_id=seed_catalog["imax_hall"].id,
        start_time=start_naive,
        end_time=start_naive + timedelta(minutes=135),
        base_price=Decimal("4000.00"),
    )
    db_session.add(st)
    db_session.flush()

    r1 = Reservation(user_id=regular_user.id, showtime_id=st.id, status=ReservationStatus.CONFIRMED, total_price=Decimal("4000.00"))
    r2 = Reservation(user_id=second_user.id, showtime_id=st.id, status=ReservationStatus.CONFIRMED, total_price=Decimal("4000.00"))
    db_session.add_all([r1, r2])
    db_session.flush()

    seat_id = seed_catalog["imax_seats"][0].id
    rs1 = ReservationSeat(
        reservation_id=r1.id, showtime_id=st.id, seat_id=seat_id, seat_price=Decimal("4000.00"), is_active=True
    )
    db_session.add(rs1)
    db_session.commit()

    # Second active row for the same (showtime_id, seat_id) must fail at DB level.
    db_session.add(
        ReservationSeat(
            reservation_id=r2.id, showtime_id=st.id, seat_id=seat_id, seat_price=Decimal("4000.00"), is_active=True
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Once deactivated (cancelled), re-booking the same seat succeeds.
    rs1 = db_session.get(ReservationSeat, rs1.id)
    rs1.is_active = False
    db_session.commit()

    db_session.add(
        ReservationSeat(
            reservation_id=r2.id, showtime_id=st.id, seat_id=seat_id, seat_price=Decimal("4000.00"), is_active=True
        )
    )
    db_session.commit()


def test_reservation_ownership_and_deletion_guards(
    client, seed_catalog, admin_headers, user_headers, second_user_headers, future_start_utc
):
    st_id = _create_showtime(
        client, admin_headers, seed_catalog["movie"].id, seed_catalog["imax_hall"].id, future_start_utc, "4000.00"
    )
    res_id = client.post(
        "/reservations",
        json={"showtime_id": st_id, "seat_ids": [seed_catalog["imax_seats"][0].id]},
        headers=user_headers,
    ).json()["id"]

    # Another regular user cannot view or cancel it; admin can view it.
    assert client.get(f"/reservations/{res_id}", headers=second_user_headers).status_code == 403
    assert client.patch(f"/reservations/{res_id}/cancel", headers=second_user_headers).status_code == 403
    assert client.get(f"/reservations/{res_id}", headers=admin_headers).status_code == 200

    # Movie and showtime with reservations cannot be deleted.
    assert client.delete(f"/showtimes/{st_id}", headers=admin_headers).status_code == 409
    assert client.delete(f"/movies/{seed_catalog['movie'].id}", headers=admin_headers).status_code == 409


def test_admin_reservations_filters_and_summary_report_lifecycle(
    client, seed_catalog, admin_headers, user_headers, future_start_utc
):
    st1_id = _create_showtime(
        client, admin_headers, seed_catalog["movie"].id, seed_catalog["imax_hall"].id, future_start_utc, "4000.00"
    )
    st2_id = _create_showtime(
        client, admin_headers, seed_catalog["movie"].id, seed_catalog["screen_1"].id, future_start_utc, "3000.00"
    )

    booking = client.post(
        "/reservations",
        json={
            "showtime_id": st1_id,
            "seat_ids": [seed_catalog["imax_seats"][0].id, seed_catalog["imax_seats"][2].id],
        },
        headers=user_headers,
    ).json()

    filtered = client.get(
        "/admin/reservations",
        params={"status": "confirmed", "showtime_id": st1_id},
        headers=admin_headers,
    )
    assert filtered.status_code == 200
    assert len(filtered.json()) == 1

    # Before cancellation: 2/8 seats sold = 25.0%, revenue = 10000.00.
    before = client.get("/admin/reports/summary", headers=admin_headers).json()
    assert before["total_movies"] == 1
    assert before["total_showtimes"] == 2
    assert before["total_reservations"] == 1
    assert before["confirmed_reservations"] == 1
    assert before["cancelled_reservations"] == 0
    assert before["total_seats_capacity"] == 8
    assert before["total_seats_sold"] == 2
    assert before["overall_occupancy_percent"] == 25.0
    assert before["total_revenue"] == "10000.00"

    by_st = {item["showtime_id"]: item for item in before["by_showtime"]}
    assert by_st[st1_id]["occupancy_percent"] == 50.0
    assert by_st[st1_id]["revenue"] == "10000.00"
    assert by_st[st2_id]["occupancy_percent"] == 0.0
    assert by_st[st2_id]["revenue"] == "0.00"

    # Cancel booking -> frees seats and excludes it from revenue.
    cancel_res = client.patch(f"/reservations/{booking['id']}/cancel", headers=user_headers)
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "cancelled"
    assert all(not s["is_active"] for s in cancel_res.json()["seats"])

    # Cancelling a second time returns 409.
    assert client.patch(f"/reservations/{booking['id']}/cancel", headers=user_headers).status_code == 409

    seat_map = client.get(f"/showtimes/{st1_id}/seats").json()
    assert seat_map["reserved_count"] == 0
    assert seat_map["available_count"] == 4

    after = client.get("/admin/reports/summary", headers=admin_headers).json()
    assert after["confirmed_reservations"] == 0
    assert after["cancelled_reservations"] == 1
    assert after["total_seats_sold"] == 0
    assert after["overall_occupancy_percent"] == 0.0
    assert after["total_revenue"] == "0.00"