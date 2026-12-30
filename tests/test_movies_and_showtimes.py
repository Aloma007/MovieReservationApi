from datetime import datetime, timedelta, timezone


def test_genres_list_create_and_duplicate(client, seed_catalog, admin_headers, user_headers):
    list_res = client.get("/genres")
    assert list_res.status_code == 200
    assert [g["name"] for g in list_res.json()] == ["Sci-Fi"]

    assert client.post("/genres", json={"name": "Action"}, headers=user_headers).status_code == 403

    create_res = client.post("/genres", json={"name": "Action"}, headers=admin_headers)
    assert create_res.status_code == 201
    assert create_res.json()["name"] == "Action"

    dup_res = client.post("/genres", json={"name": "action"}, headers=admin_headers)
    assert dup_res.status_code == 409


def test_movie_crud_and_admin_guard(client, seed_catalog, admin_headers, user_headers):
    payload = {
        "title": "Interstellar",
        "description": "A team travels through a wormhole.",
        "poster_url": "https://example.com/interstellar.jpg",
        "duration_minutes": 169,
        "genre_id": seed_catalog["genre"].id,
    }
    assert client.post("/movies", json=payload, headers=user_headers).status_code == 403

    create_res = client.post("/movies", json=payload, headers=admin_headers)
    assert create_res.status_code == 201
    movie_id = create_res.json()["id"]

    search_res = client.get("/movies", params={"search": "inter"})
    assert search_res.status_code == 200
    assert [m["title"] for m in search_res.json()] == ["Interstellar"]

    patch_res = client.patch(
        f"/movies/{movie_id}",
        json={"duration_minutes": 170},
        headers=admin_headers,
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["duration_minutes"] == 170

    del_res = client.delete(f"/movies/{movie_id}", headers=admin_headers)
    assert del_res.status_code == 204
    assert client.get(f"/movies/{movie_id}").status_code == 404


def test_showtime_auto_end_time_and_date_filter(client, seed_catalog, admin_headers, future_start_utc):
    res = client.post(
        "/showtimes",
        json={
            "movie_id": seed_catalog["movie"].id,
            "auditorium_id": seed_catalog["imax_hall"].id,
            "start_time": future_start_utc.isoformat(),
            "base_price": "4000.00",
            "cleanup_buffer_minutes": 15,
        },
        headers=admin_headers,
    )
    assert res.status_code == 201
    data = res.json()
    expected_end = future_start_utc + timedelta(minutes=120 + 15)
    assert datetime.fromisoformat(data["end_time"]) == expected_end

    show_date = future_start_utc.date().isoformat()
    match_res = client.get("/movies", params={"show_date": show_date})
    assert match_res.status_code == 200
    assert len(match_res.json()) == 1
    assert len(match_res.json()[0]["showtimes"]) == 1

    miss_date = (future_start_utc + timedelta(days=5)).date().isoformat()
    miss_res = client.get("/movies", params={"show_date": miss_date})
    assert miss_res.status_code == 200
    assert miss_res.json() == []


def test_showtime_past_start_time_rejected(client, seed_catalog, admin_headers):
    past = datetime.now(timezone.utc) - timedelta(hours=2)
    res = client.post(
        "/showtimes",
        json={
            "movie_id": seed_catalog["movie"].id,
            "auditorium_id": seed_catalog["imax_hall"].id,
            "start_time": past.isoformat(),
            "base_price": "4000.00",
        },
        headers=admin_headers,
    )
    assert res.status_code == 400


def test_showtime_overlap_rules(client, seed_catalog, admin_headers, future_start_utc):
    movie_id = seed_catalog["movie"].id
    imax_id = seed_catalog["imax_hall"].id
    screen_1_id = seed_catalog["screen_1"].id

    first = client.post(
        "/showtimes",
        json={
            "movie_id": movie_id,
            "auditorium_id": imax_id,
            "start_time": future_start_utc.isoformat(),
            "base_price": "4000.00",
            "cleanup_buffer_minutes": 15,
        },
        headers=admin_headers,
    )
    assert first.status_code == 201

    # Overlapping in the same auditorium -> 409 Conflict.
    overlap = client.post(
        "/showtimes",
        json={
            "movie_id": movie_id,
            "auditorium_id": imax_id,
            "start_time": (future_start_utc + timedelta(minutes=60)).isoformat(),
            "base_price": "4000.00",
        },
        headers=admin_headers,
    )
    assert overlap.status_code == 409

    # Exact back-to-back start (120 + 15 mins later) -> allowed.
    back_to_back = client.post(
        "/showtimes",
        json={
            "movie_id": movie_id,
            "auditorium_id": imax_id,
            "start_time": (future_start_utc + timedelta(minutes=135)).isoformat(),
            "base_price": "4000.00",
        },
        headers=admin_headers,
    )
    assert back_to_back.status_code == 201

    # Same time in a different auditorium -> allowed.
    other_hall = client.post(
        "/showtimes",
        json={
            "movie_id": movie_id,
            "auditorium_id": screen_1_id,
            "start_time": future_start_utc.isoformat(),
            "base_price": "3000.00",
        },
        headers=admin_headers,
    )
    assert other_hall.status_code == 201