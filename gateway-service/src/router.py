import uuid

from fastapi import APIRouter, Depends, Query, Response, status

from src import clients, service
from src.auth import AuthUser, current_user
from src.schemas import (
    BookReservationResponse,
    ErrorResponse,
    LibraryBookResponse,
    LibraryResponse,
    PageResponse,
    ReturnBookRequest,
    TakeBookRequest,
    TakeBookResponse,
    UserRatingResponse,
    ValidationErrorResponse,
)

API_PREFIX = "/api/v1"

DEFAULT_PAGE = 1
DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100

NOT_FOUND = {status.HTTP_404_NOT_FOUND: {"model": ErrorResponse}}
BAD_REQUEST = {status.HTTP_400_BAD_REQUEST: {"model": ValidationErrorResponse}}

UNAUTHORIZED = {status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse}}

# Все эндпоинты /api/v1/** требуют Bearer-токен (dependency current_user).
router = APIRouter(prefix=API_PREFIX, tags=["Gateway API"], responses=UNAUTHORIZED)



@router.get("/libraries", response_model=PageResponse[LibraryResponse])
async def list_libraries(
    city: str,
    page: int = Query(DEFAULT_PAGE, ge=0),
    size: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    user: AuthUser = Depends(current_user),
) -> PageResponse[LibraryResponse]:
    return PageResponse[LibraryResponse].model_validate(
        await clients.list_libraries(user.token, city, page, size)
    )


@router.get(
    "/libraries/{library_uid}/books",
    response_model=PageResponse[LibraryBookResponse],
    responses=NOT_FOUND,
)
async def list_library_books(
    library_uid: uuid.UUID,
    show_all: bool = Query(False, alias="showAll"),
    page: int = Query(DEFAULT_PAGE, ge=0),
    size: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    user: AuthUser = Depends(current_user),
) -> PageResponse[LibraryBookResponse]:
    return PageResponse[LibraryBookResponse].model_validate(
        await clients.list_library_books(user.token, library_uid, show_all, page, size)
    )


@router.get(
    "/reservations",
    response_model=list[BookReservationResponse],
    response_model_exclude_none=True,
)
async def list_reservations(
    user: AuthUser = Depends(current_user),
) -> list[BookReservationResponse]:
    return await service.list_user_reservations(user)


@router.post("/reservations", response_model=TakeBookResponse, responses=BAD_REQUEST)
async def take_book(
    request: TakeBookRequest, user: AuthUser = Depends(current_user)
) -> TakeBookResponse:
    return await service.rent_book(user, request)


@router.post(
    "/reservations/{reservation_uid}/return",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=NOT_FOUND,
)
async def return_book(
    reservation_uid: uuid.UUID,
    request: ReturnBookRequest,
    user: AuthUser = Depends(current_user),
) -> Response:
    await service.return_book(user, reservation_uid, request)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/rating", response_model=UserRatingResponse)
async def get_rating(
    user: AuthUser = Depends(current_user),
) -> UserRatingResponse:
    return await service.get_user_rating(user)
