from __future__ import annotations

import sqlite3
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

import main


@pytest.fixture
def client(tmp_path, monkeypatch) -> Iterator[TestClient]:
    monkeypatch.setattr(main, "DATABASE_PATH", tmp_path / "test-flights.db")
    monkeypatch.setenv("RIHAL_USERNAME", "manager")
    monkeypatch.setenv("RIHAL_PASSWORD", "strong-test-password")
    monkeypatch.setenv("RIHAL_SESSION_SECRET", "test-session-secret")
    with TestClient(main.app) as test_client:
        yield test_client


def sign_in(client: TestClient, username: str = "manager", password: str = "strong-test-password") -> None:
    response = client.post(
        "/api/auth/login", json={"username": username, "password": password}
    )
    assert response.status_code == 200


def create_flight(client: TestClient, *, capacity: int = 3, flight_status: str = "scheduled") -> dict:
    response = client.post(
        "/api/flights",
        json={
            "flight_number": "RH-204",
            "origin": "الرياض",
            "destination": "جدة",
            "departure_time": "2026-12-01T10:00:00+03:00",
            "arrival_time": "2026-12-01T12:00:00+03:00",
            "capacity": capacity,
            "price": 450,
            "status": flight_status,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_flight_pagination_filters_and_csv_export(client: TestClient) -> None:
    sign_in(client)
    for index in range(3):
        response = client.post(
            "/api/flights",
            json={
                "flight_number": f"RH-{300 + index}",
                "origin": "الرياض",
                "destination": "جدة",
                "departure_time": f"2026-12-0{index + 1}T10:00:00+03:00",
                "arrival_time": f"2026-12-0{index + 1}T12:00:00+03:00",
                "capacity": 20,
                "price": 450 + index,
                "status": "scheduled",
            },
        )
        assert response.status_code == 201

    page = client.get("/api/flights/page?page=2&page_size=2")
    assert page.status_code == 200
    assert page.json()["total"] == 3
    assert page.json()["total_pages"] == 2
    assert len(page.json()["items"]) == 1

    filtered = client.get("/api/flights/page?start_date=2026-12-02&end_date=2026-12-02")
    assert filtered.json()["total"] == 1
    sorted_page = client.get(
        "/api/flights/page?sort_by=price&sort_order=desc&page_size=3"
    )
    assert sorted_page.json()["items"][0]["price"] == 452
    exported = client.get("/api/flights/export.csv")
    assert exported.status_code == 200
    assert "text/csv" in exported.headers["content-type"]
    assert "RH-300" in exported.content.decode("utf-8-sig")


def test_bookings_respect_capacity_and_keep_history(client: TestClient) -> None:
    sign_in(client)
    flight = create_flight(client, capacity=2)
    booking_body = {
        "flight_id": flight["id"],
        "passenger_name": "سارة أحمد",
        "phone": "+966 555 123 456",
        "email": "sara@example.com",
        "seats": 2,
    }
    created = client.post("/api/bookings", json=booking_body)
    assert created.status_code == 201
    assert created.json()["status"] == "confirmed"

    full = client.post("/api/bookings", json={**booking_body, "passenger_name": "اسم آخر", "seats": 1})
    assert full.status_code == 409
    reduced_capacity = client.put(
        f"/api/flights/{flight['id']}",
        json={
            **flight,
            "capacity": 1,
        },
    )
    assert reduced_capacity.status_code == 409

    cancelled = client.patch(
        f"/api/bookings/{created.json()['id']}", json={"status": "cancelled"}
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    deleted = client.delete(f"/api/flights/{flight['id']}")
    assert deleted.status_code == 409
    assert client.get("/api/bookings").json()["total"] == 1


def test_staff_permissions_and_admin_backup(client: TestClient) -> None:
    sign_in(client)
    created = client.post(
        "/api/users",
        json={
            "username": "operator",
            "password": "another-strong-password",
            "role": "staff",
        },
    )
    assert created.status_code == 201
    audit = client.get("/api/audit?page=1&page_size=1")
    assert audit.status_code == 200
    assert audit.json()["total"] >= 1
    backup = client.get("/api/admin/backup")
    assert backup.status_code == 200
    assert backup.headers["content-type"] == "application/vnd.sqlite3"

    client.post("/api/auth/logout")
    sign_in(client, "operator", "another-strong-password")
    assert client.get("/api/users").status_code == 403
    assert client.get("/api/audit").status_code == 403
    assert client.get("/api/flights/page").status_code == 200


def test_login_rate_limit_persists_failed_attempts(client: TestClient) -> None:
    for _ in range(main.LOGIN_FAILURE_LIMIT):
        response = client.post(
            "/api/auth/login",
            json={"username": "manager", "password": "incorrect-password"},
        )
        assert response.status_code == 401
    limited = client.post(
        "/api/auth/login",
        json={"username": "manager", "password": "strong-test-password"},
    )
    assert limited.status_code == 429
    assert int(limited.headers["retry-after"]) > 0


def test_delayed_flight_notifies_other_active_users(client: TestClient) -> None:
    sign_in(client)
    created_user = client.post(
        "/api/users",
        json={
            "username": "observer",
            "password": "observer-strong-password",
            "role": "staff",
        },
    )
    assert created_user.status_code == 201
    create_flight(client, flight_status="delayed")
    client.post("/api/auth/logout")
    sign_in(client, "observer", "observer-strong-password")
    notifications = client.get("/api/notifications").json()
    assert notifications["unread"] == 1
    assert "RH-204" in notifications["items"][0]["message"]


def test_existing_flight_database_is_migrated_without_data_loss(tmp_path, monkeypatch) -> None:
    database_path = tmp_path / "legacy.db"
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            CREATE TABLE flights (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                flight_number TEXT NOT NULL UNIQUE COLLATE NOCASE,
                origin TEXT NOT NULL,
                destination TEXT NOT NULL,
                departure_time TEXT NOT NULL,
                arrival_time TEXT NOT NULL,
                capacity INTEGER NOT NULL CHECK (capacity > 0),
                price REAL NOT NULL CHECK (price >= 0),
                status TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            INSERT INTO flights(
                flight_number, origin, destination, departure_time, arrival_time,
                capacity, price, status, created_at
            ) VALUES ('RH-999', 'الرياض', 'جدة',
                      '2026-12-01T10:00:00+03:00', '2026-12-01T12:00:00+03:00',
                      100, 300, 'scheduled', '2026-11-01T10:00:00+03:00')
            """
        )
    monkeypatch.setattr(main, "DATABASE_PATH", database_path)
    monkeypatch.setenv("RIHAL_USERNAME", "manager")
    monkeypatch.setenv("RIHAL_PASSWORD", "strong-test-password")
    with TestClient(main.app) as migrated_client:
        sign_in(migrated_client)
        flights = migrated_client.get("/api/flights").json()
        assert len(flights) == 1
        assert flights[0]["flight_number"] == "RH-999"
        assert migrated_client.get("/api/bookings").json()["total"] == 0
