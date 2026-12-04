import asyncio

from src import clients, service
from tests.tokens import bearer, make_token

USER = "Test Max"
TOKEN = make_token(USER)
HEADERS = bearer(TOKEN)
BOOK_UID = "f7cdc58f-2caf-4b15-9727-f89dcc629b27"
LIBRARY_UID = "83575e12-7ce0-48ee-9931-51919ff3c9ee"
RESERVATION_UID = "f464ca3a-fcf7-4e3f-86f0-76c7bba96f72"
TILL_DATE = "2021-10-11"

LIBRARY = {
    "libraryUid": LIBRARY_UID,
    "name": "Библиотека имени 7 Непьющих",
    "address": "2-я Бауманская ул., д.5, стр.1",
    "city": "Москва",
}
BOOK = {
    "bookUid": BOOK_UID,
    "name": "Краткий курс C++ в 7 томах",
    "author": "Бьерн Страуструп",
    "genre": "Научная фантастика",
    "condition": "EXCELLENT",
}
RESERVATION = {
    "reservationUid": RESERVATION_UID,
    "username": USER,
    "bookUid": BOOK_UID,
    "libraryUid": LIBRARY_UID,
    "status": "RENTED",
    "startDate": "2021-10-09",
    "tillDate": TILL_DATE,
}

LIBRARY_PATH = f"/api/v1/libraries/{LIBRARY_UID}"
BOOK_PATH = f"/api/v1/books/{BOOK_UID}"
RESERVATIONS_PATH = "/api/v1/reservations"
RATING_PATH = "/api/v1/rating"
TAKE_PATH = f"{LIBRARY_PATH}/books/{BOOK_UID}/take"
RETURN_BOOK_PATH = f"{LIBRARY_PATH}/books/{BOOK_UID}/return"
RESERVATION_PATH = f"{RESERVATIONS_PATH}/{RESERVATION_UID}"
CLOSE_PATH = f"{RESERVATION_PATH}/return"


def _arrange_rent(upstream, stars=75, rented=()):
    upstream.on("GET", LIBRARY_PATH, LIBRARY)
    upstream.on("GET", BOOK_PATH, BOOK)
    upstream.on("GET", RATING_PATH, {"stars": stars})
    upstream.on("GET", RESERVATIONS_PATH, list(rented))
    upstream.on("POST", TAKE_PATH, {"availableCount": 0})
    upstream.on("POST", RESERVATIONS_PATH, RESERVATION)


def _rent(client):
    return client.post(
        RESERVATIONS_PATH,
        headers=HEADERS,
        json={"bookUid": BOOK_UID, "libraryUid": LIBRARY_UID, "tillDate": TILL_DATE},
    )


def _arrange_return(upstream, status="RETURNED", condition="EXCELLENT"):
    upstream.on("POST", CLOSE_PATH, {**RESERVATION, "status": status})
    upstream.on("POST", RETURN_BOOK_PATH, {"availableCount": 1})
    upstream.on("GET", BOOK_PATH, {**BOOK, "condition": condition})
    upstream.on("PATCH", RATING_PATH, {"stars": 75})


def _return(client, condition="EXCELLENT"):
    return client.post(
        CLOSE_PATH, headers=HEADERS, json={"condition": condition, "date": TILL_DATE}
    )


def test_health_returns_status_up(client):
    response = client.get("/manage/health")

    assert response.status_code == 200
    assert response.json() == {"status": "UP"}


def test_list_libraries_passes_query_to_library_service(client, upstream):
    upstream.on("GET", "/api/v1/libraries", {"page": 1, "pageSize": 10, "totalElements": 1, "items": [LIBRARY]})

    response = client.get(
        "/api/v1/libraries", params={"city": "Москва", "page": 1, "size": 10}, headers=HEADERS
    )

    assert response.status_code == 200
    assert response.json()["items"][0]["libraryUid"] == LIBRARY_UID
    assert upstream.request("GET", "/api/v1/libraries").url.params["city"] == "Москва"


def test_list_books_forwards_show_all_flag(client, upstream):
    upstream.on("GET", f"{LIBRARY_PATH}/books", {"page": 1, "pageSize": 10, "totalElements": 0, "items": []})

    client.get(
        f"/api/v1/libraries/{LIBRARY_UID}/books", params={"showAll": True}, headers=HEADERS
    )

    assert upstream.request("GET", f"{LIBRARY_PATH}/books").url.params["showAll"] == "true"


def test_rent_returns_reservation_with_rating(client, upstream):
    _arrange_rent(upstream)

    response = _rent(client)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "RENTED"
    assert body["tillDate"] == TILL_DATE
    assert body["book"]["bookUid"] == BOOK_UID
    assert body["library"]["city"] == "Москва"
    assert body["rating"]["stars"] == 75


def test_rent_is_rejected_when_rented_count_reaches_stars(client, upstream):
    _arrange_rent(upstream, stars=1, rented=[RESERVATION])

    response = _rent(client)

    assert response.status_code == 409
    assert upstream.called("POST", TAKE_PATH) == 0
    assert upstream.called("POST", RESERVATIONS_PATH) == 0


def test_rent_without_available_copies_rolls_back_reservation(client, upstream):
    _arrange_rent(upstream)
    upstream.on("POST", TAKE_PATH, {"message": "not available"}, status_code=409)
    upstream.on("DELETE", RESERVATION_PATH, status_code=204)

    response = _rent(client)

    assert response.status_code == 409
    assert upstream.called("DELETE", RESERVATION_PATH) == 1


def test_rent_with_unknown_library_returns_404(client, upstream):
    _arrange_rent(upstream)
    upstream.on("GET", LIBRARY_PATH, {"message": "not found"}, status_code=404)

    response = _rent(client)

    assert response.status_code == 404


def test_unavailable_service_returns_503(client, upstream):
    _arrange_rent(upstream)
    upstream.fail("GET", RATING_PATH)

    response = _rent(client)

    assert response.status_code == 503


def test_list_reservations_enriches_with_book_and_library(client, upstream):
    upstream.on("GET", RESERVATIONS_PATH, [RESERVATION])
    upstream.on("GET", "/api/v1/lookup/books", [BOOK])
    upstream.on("GET", "/api/v1/lookup/libraries", [LIBRARY])

    response = client.get(RESERVATIONS_PATH, headers=HEADERS)

    assert response.status_code == 200
    item = response.json()[0]
    assert item["book"]["name"] == BOOK["name"]
    assert item["library"]["name"] == LIBRARY["name"]


def test_return_in_time_and_in_condition_adds_one_star(client, upstream):
    _arrange_return(upstream)

    response = _return(client)

    assert response.status_code == 204
    assert upstream.request("PATCH", RATING_PATH).read() == b'{"delta":1}'


def test_expired_return_costs_ten_stars(client, upstream):
    _arrange_return(upstream, status="EXPIRED")

    _return(client)

    assert upstream.request("PATCH", RATING_PATH).read() == b'{"delta":-10}'


def test_damaged_book_costs_ten_stars(client, upstream):
    _arrange_return(upstream)

    _return(client, condition="BAD")

    assert upstream.request("PATCH", RATING_PATH).read() == b'{"delta":-10}'


def test_expired_and_damaged_return_costs_twenty_stars(client, upstream):
    _arrange_return(upstream, status="EXPIRED")

    _return(client, condition="GOOD")

    assert upstream.request("PATCH", RATING_PATH).read() == b'{"delta":-20}'


def test_rating_is_taken_from_rating_service(client, upstream):
    upstream.on("GET", RATING_PATH, {"stars": 42})

    response = client.get(RATING_PATH, headers=HEADERS)

    assert response.status_code == 200
    assert response.json() == {"stars": 42}


def test_request_without_token_returns_401_and_skips_services(client, upstream):
    response = client.get(RATING_PATH)

    assert response.status_code == 401
    assert upstream.requests == []


def test_token_is_forwarded_to_services(client, upstream):
    upstream.on("GET", RATING_PATH, {"stars": 75})

    response = client.get(RATING_PATH, headers=HEADERS)

    assert response.status_code == 200
    forwarded = upstream.request("GET", RATING_PATH).headers
    assert forwarded["Authorization"] == f"Bearer {TOKEN}"
    assert "X-User-Name" not in forwarded



def test_upstream_401_is_returned_as_401(client, upstream):
    upstream.on("GET", RATING_PATH, {"message": "Invalid token: Signature has expired"}, 401)

    response = client.get(RATING_PATH, headers=HEADERS)

    assert response.status_code == 401
    assert response.json() == {"message": "Invalid token: Signature has expired"}

# --- ЛР3: отказоустойчивость ---


def test_unavailable_rating_returns_bonus_service_message(client, upstream):
    upstream.fail("GET", RATING_PATH)

    response = client.get(RATING_PATH, headers=HEADERS)

    assert response.status_code == 503
    assert response.json() == {"message": "Bonus Service unavailable"}


def test_open_breaker_answers_without_calling_service(client, upstream):
    upstream.fail("GET", RATING_PATH)

    responses = [client.get(RATING_PATH, headers=HEADERS) for _ in range(5)]

    assert all(r.status_code == 503 for r in responses)
    assert upstream.called("GET", RATING_PATH) == 3


def test_breaker_counts_failures_per_service(client, upstream):
    upstream.fail("GET", RATING_PATH)
    upstream.on("GET", "/api/v1/libraries", {"page": 1, "pageSize": 10, "totalElements": 0, "items": []})
    for _ in range(5):
        client.get(RATING_PATH, headers=HEADERS)

    response = client.get("/api/v1/libraries", params={"city": "Москва"}, headers=HEADERS)

    assert response.status_code == 200


def test_reservations_fall_back_to_uids_when_library_is_down(client, upstream):
    upstream.on("GET", RESERVATIONS_PATH, [RESERVATION])
    upstream.fail("GET", "/api/v1/lookup/books")
    upstream.fail("GET", "/api/v1/lookup/libraries")

    response = client.get(RESERVATIONS_PATH, headers=HEADERS)

    assert response.status_code == 200
    item = response.json()[0]
    assert item["reservationUid"] == RESERVATION_UID
    assert item["book"] == {"bookUid": BOOK_UID}
    assert item["library"] == {"libraryUid": LIBRARY_UID}


def test_reservations_return_503_when_reservation_service_is_down(client, upstream):
    upstream.fail("GET", RESERVATIONS_PATH)

    response = client.get(RESERVATIONS_PATH, headers=HEADERS)

    assert response.status_code == 503


def test_rent_with_rating_down_changes_nothing(client, upstream):
    _arrange_rent(upstream)
    upstream.fail("GET", RATING_PATH)

    response = _rent(client)

    assert response.status_code == 503
    assert response.json() == {"message": "Bonus Service unavailable"}
    assert upstream.called("POST", RESERVATIONS_PATH) == 0
    assert upstream.called("POST", TAKE_PATH) == 0


def test_rent_creates_reservation_before_taking_book(client, upstream):
    _arrange_rent(upstream)

    _rent(client)

    paths = [(r.method, r.url.path) for r in upstream.requests]
    assert paths.index(("POST", RESERVATIONS_PATH)) < paths.index(("POST", TAKE_PATH))


def test_rent_rolls_back_reservation_when_library_fails_to_take_book(client, upstream):
    _arrange_rent(upstream)
    upstream.fail("POST", TAKE_PATH)
    upstream.on("DELETE", RESERVATION_PATH, status_code=204)

    response = _rent(client)

    assert response.status_code == 503
    assert upstream.called("DELETE", RESERVATION_PATH) == 1


def test_failed_rollback_is_queued_for_retry(client, upstream):
    _arrange_rent(upstream)
    upstream.fail("POST", TAKE_PATH)
    upstream.fail("DELETE", RESERVATION_PATH)

    response = _rent(client)

    assert response.status_code == 503
    assert service.retry_queue.size == 1


def test_return_with_rating_down_succeeds_and_queues_rating_update(client, upstream):
    _arrange_return(upstream)
    upstream.fail("PATCH", RATING_PATH)

    response = _return(client)

    assert response.status_code == 204
    assert upstream.called("POST", RETURN_BOOK_PATH) == 1
    assert service.retry_queue.size == 1


def test_return_with_library_down_queues_library_and_rating_steps(client, upstream):
    _arrange_return(upstream)
    upstream.fail("POST", RETURN_BOOK_PATH)
    upstream.fail("GET", BOOK_PATH)

    response = _return(client)

    assert response.status_code == 204
    assert upstream.called("PATCH", RATING_PATH) == 0
    assert service.retry_queue.size == 2


def test_queued_rating_update_is_applied_when_service_recovers(client, upstream, monkeypatch):
    monkeypatch.setattr(service, "retry_queue", service.RetryQueue(retry_interval=0))
    _arrange_return(upstream)
    upstream.fail("PATCH", RATING_PATH)
    _return(client)

    upstream.on("PATCH", RATING_PATH, {"stars": 76})
    clients.reset_breakers()
    asyncio.run(service.retry_queue.process_next())

    assert service.retry_queue.size == 0
    assert upstream.request("PATCH", RATING_PATH).read() == b'{"delta":1}'


def test_return_with_reservation_down_returns_503(client, upstream):
    upstream.fail("POST", CLOSE_PATH)

    response = _return(client)

    assert response.status_code == 503
