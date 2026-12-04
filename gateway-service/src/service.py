import asyncio
import logging
import uuid
from collections.abc import Awaitable
from typing import Any

from src import clients
from src.auth import AuthUser
from src.config import RETRY_INTERVAL_SECONDS
from src.errors import RentalLimitReachedError, ServiceUnavailableError
from src.retry_queue import RetryQueue, RetryTask
from src.schemas import (
    BookInfo,
    BookReservationResponse,
    LibraryInfo,
    ReservationStatus,
    ReturnBookRequest,
    TakeBookRequest,
    TakeBookResponse,
    UserRatingResponse,
)

CONDITION_RANK = {"BAD": 1, "GOOD": 2, "EXCELLENT": 3}
EXPIRED_PENALTY = -10
CONDITION_PENALTY = -10
IN_TIME_BONUS = 1

logger = logging.getLogger(__name__)

retry_queue = RetryQueue(RETRY_INTERVAL_SECONDS)


def _by_uid(items: list[dict[str, Any]], key: str) -> dict[str, dict[str, Any]]:
    return {item[key]: item for item in items}


async def get_user_rating(user: AuthUser) -> UserRatingResponse:
    return UserRatingResponse.model_validate(await clients.get_rating(user.token))


async def list_user_reservations(user: AuthUser) -> list[BookReservationResponse]:
    """Собирает брони пользователя, дополняя их данными каталога.

    Reservation Service — критичный источник: без него 503. Library Service —
    нет: если он недоступен, в `book` и `library` остаются только uid.
    """
    reservations = await clients.list_reservations(user.token)
    if not reservations:
        return []

    book_uids = list({item["bookUid"] for item in reservations})
    library_uids = list({item["libraryUid"] for item in reservations})
    books, libraries = await asyncio.gather(
        _or_empty(clients.lookup_books(user.token, book_uids)),
        _or_empty(clients.lookup_libraries(user.token, library_uids)),
    )
    books_by_uid = _by_uid(books, "bookUid")
    libraries_by_uid = _by_uid(libraries, "libraryUid")

    return [
        BookReservationResponse(
            reservation_uid=item["reservationUid"],
            status=item["status"],
            start_date=item["startDate"],
            till_date=item["tillDate"],
            book=BookInfo.model_validate(
                books_by_uid.get(item["bookUid"], {"bookUid": item["bookUid"]})
            ),
            library=LibraryInfo.model_validate(
                libraries_by_uid.get(item["libraryUid"], {"libraryUid": item["libraryUid"]})
            ),
        )
        for item in reservations
    ]


async def _or_empty(lookup: Awaitable[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Fallback для некритичного источника: недоступен — пустой список."""
    try:
        return await lookup
    except ServiceUnavailableError as error:
        logger.warning("Fallback вместо данных каталога: %s", error)
        return []


async def rent_book(user: AuthUser, request: TakeBookRequest) -> TakeBookResponse:
    """Выдаёт книгу, если звёзд рейтинга хватает на ещё одну аренду.

    Сначала все проверки (Library + Rating + Reservation) — при недоступности
    любого сервиса ничего не изменено. Затем бронь, затем списание экземпляра;
    если библиотека не подтвердила списание, бронь откатывается.
    """
    library, book, rating, rented = await asyncio.gather(
        clients.get_library(user.token, request.library_uid),
        clients.get_book(user.token, request.book_uid),
        clients.get_rating(user.token),
        clients.list_reservations(user.token, ReservationStatus.RENTED),
    )

    if len(rented) >= rating["stars"]:
        raise RentalLimitReachedError

    reservation = await clients.create_reservation(
        user.token,
        {
            "bookUid": str(request.book_uid),
            "libraryUid": str(request.library_uid),
            "tillDate": request.till_date.isoformat(),
        },
    )
    reservation_uid = uuid.UUID(reservation["reservationUid"])
    try:
        await clients.take_book(user.token, request.library_uid, request.book_uid)
    except Exception:
        await _run_or_defer(
            f"откат брони {reservation_uid}",
            lambda: clients.cancel_reservation(user.token, reservation_uid),
        )
        raise

    return TakeBookResponse(
        reservation_uid=reservation_uid,
        status=reservation["status"],
        start_date=reservation["startDate"],
        till_date=reservation["tillDate"],
        book=BookInfo.model_validate(book),
        library=LibraryInfo.model_validate(library),
        rating=UserRatingResponse.model_validate(rating),
    )


async def return_book(
    user: AuthUser, reservation_uid: uuid.UUID, request: ReturnBookRequest
) -> None:
    """Возвращает книгу: Reservation обязателен, Library и Rating — через очередь.

    Если Library или Rating недоступны, шаг ставится в очередь шлюза
    и повторяется до успеха, а пользователь сразу получает успешный ответ.
    Задача в очереди держит access-токен пользователя: его TTL в realm (1 ч)
    заведомо больше времени восстановления сервиса.
    """
    reservation = await clients.close_reservation(
        user.token, reservation_uid, {"date": request.date.isoformat()}
    )
    library_uid = uuid.UUID(reservation["libraryUid"])
    book_uid = uuid.UUID(reservation["bookUid"])

    await _run_or_defer(
        f"возврат книги {book_uid} в библиотеку {library_uid}",
        lambda: clients.return_book(user.token, library_uid, book_uid),
    )
    await _run_or_defer(
        f"изменение рейтинга {user.name} за бронь {reservation_uid}",
        lambda: _apply_rating_change(
            user.token, book_uid, reservation["status"], request.condition
        ),
    )


async def _apply_rating_change(
    token: str, book_uid: uuid.UUID, status: str, returned_condition: str
) -> None:
    book = await clients.get_book(token, book_uid)
    delta = _rating_delta(status, returned_condition, book["condition"])
    await clients.update_rating(token, delta)


async def _run_or_defer(description: str, task: RetryTask) -> None:
    """Выполняет шаг сразу, а при недоступности сервиса — ставит в очередь."""
    try:
        await task()
    except ServiceUnavailableError:
        retry_queue.put(description, task)


def _rating_delta(status: str, returned_condition: str, original_condition: str) -> int:
    """Штрафует за просрочку и за порчу по отдельности, иначе поощряет."""
    delta = 0
    if status == ReservationStatus.EXPIRED:
        delta += EXPIRED_PENALTY
    if CONDITION_RANK[returned_condition] < CONDITION_RANK[original_condition]:
        delta += CONDITION_PENALTY
    return delta if delta else IN_TIME_BONUS
