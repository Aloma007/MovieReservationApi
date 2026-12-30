from sqlalchemy import func, select

from app.models import Genre
from app.services import tmdb as tmdb_service


def test_tmdb_endpoints_require_admin(client, user_headers):
    assert client.get("/admin/tmdb/search", params={"query": "dune"}).status_code == 401
    assert client.get("/admin/tmdb/search", params={"query": "dune"}, headers=user_headers).status_code == 403
    assert client.post("/admin/tmdb/import/157336", headers=user_headers).status_code == 403


def test_tmdb_search_returns_parsed_results(client, admin_headers, monkeypatch):
    def fake_request(path, params=None):
        assert path == "/search/movie"
        assert params["query"] == "interstellar"
        return {
            "results": [
                {
                    "id": 157336,
                    "title": "Interstellar",
                    "overview": "Explorers travel through a wormhole.",
                    "release_date": "2014-11-05",
                    "poster_path": "/gEU2QniE6E77NI6lCU6MxlNBvIx.jpg",
                },
                {
                    "id": 999,
                    "title": "No Poster Film",
                    "overview": "",
                    "release_date": "",
                    "poster_path": None,
                },
            ]
        }

    monkeypatch.setattr(tmdb_service, "_request_tmdb", fake_request)

    res = client.get("/admin/tmdb/search", params={"query": "interstellar"}, headers=admin_headers)
    assert res.status_code == 200
    data = res.json()
    assert len(data) == 2
    assert data[0]["tmdb_id"] == 157336
    assert data[0]["poster_url"] == "https://image.tmdb.org/t/p/w500/gEU2QniE6E77NI6lCU6MxlNBvIx.jpg"
    assert data[1]["poster_url"] is None
    assert data[1]["release_date"] is None


def test_tmdb_import_creates_and_reuses_genre_and_blocks_duplicate(
    db_session, client, admin_headers, monkeypatch
):
    payloads = {
        "/movie/157336": {
            "id": 157336,
            "title": "Interstellar",
            "overview": "Explorers travel through a wormhole.",
            "runtime": 169,
            "poster_path": "/interstellar.jpg",
            "genres": [{"id": 878, "name": "Science Fiction"}],
        },
        "/movie/603": {
            "id": 603,
            "title": "The Matrix",
            "overview": "A hacker discovers reality is a simulation.",
            "runtime": 136,
            "poster_path": "/matrix.jpg",
            "genres": [{"id": 878, "name": "science fiction"}],
        },
    }

    monkeypatch.setattr(tmdb_service, "_request_tmdb", lambda path, params=None: payloads[path])

    first = client.post("/admin/tmdb/import/157336", headers=admin_headers)
    assert first.status_code == 201
    first_data = first.json()
    assert first_data["title"] == "Interstellar"
    assert first_data["duration_minutes"] == 169
    assert first_data["genre_name"] == "Science Fiction"

    # Re-importing the same movie returns 409 Conflict.
    dup = client.post("/admin/tmdb/import/157336", headers=admin_headers)
    assert dup.status_code == 409

    # Second movie with same genre (different casing) reuses the existing genre row.
    second = client.post("/admin/tmdb/import/603", headers=admin_headers)
    assert second.status_code == 201
    assert second.json()["genre_id"] == first_data["genre_id"]

    genre_count = db_session.scalar(select(func.count()).select_from(Genre))
    assert genre_count == 1


def test_tmdb_import_rejects_missing_runtime(client, admin_headers, monkeypatch):
    monkeypatch.setattr(
        tmdb_service,
        "_request_tmdb",
        lambda path, params=None: {
            "id": 555,
            "title": "Unreleased Film",
            "overview": "Coming soon.",
            "runtime": 0,
            "poster_path": None,
            "genres": [],
        },
    )

    res = client.post("/admin/tmdb/import/555", headers=admin_headers)
    assert res.status_code == 400


def test_tmdb_missing_token_returns_503(client, admin_headers, monkeypatch):
    monkeypatch.setattr(tmdb_service, "_get_tmdb_token", lambda: "")

    res = client.get("/admin/tmdb/search", params={"query": "dune"}, headers=admin_headers)
    assert res.status_code == 503