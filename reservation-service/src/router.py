import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from src import repository
from src.auth import current_username
from src.database import get_db
from src.schemas import (
    CreateReservationRequest,
    ErrorResponse,
    ReservationResponse,
    ReservationStatus,
    ReturnReservationRequest,
)

API_PREFIX = "/api/v1/reservations"

router = APIRouter(prefix=API_PREFIX, tags=["Reservation"])


@router.get("", response_model=list[ReservationResponse])
def list_reservations(
    status_filter: ReservationStatus | None = Query(None, alias="status"),
    username: str = Depends(current_username),
    session: Session = Depends(get_db),
) -> list[ReservationResponse]:
    reservations = repository.list_reservations(session, username, status_filter)
    return [ReservationResponse.model_validate(item) for item in reservations]


@router.post("", response_model=ReservationResponse)
def create_reservation(
    request: CreateReservationRequest,
    username: str = Depends(current_username),
    session: Session = Depends(get_db),
) -> ReservationResponse:
    return ReservationResponse.model_validate(
        repository.create_reservation(session, username, request)
    )


@router.post(
    "/{reservation_uid}/return",
    response_model=ReservationResponse,
    responses={
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
        status.HTTP_409_CONFLICT: {"model": ErrorResponse},
    },
)
def return_reservation(
    reservation_uid: uuid.UUID,
    request: ReturnReservationRequest,
    username: str = Depends(current_username),
    session: Session = Depends(get_db),
) -> ReservationResponse:
    return ReservationResponse.model_validate(
        repository.close_reservation(session, username, reservation_uid, request.date)
    )


@router.delete(
    "/{reservation_uid}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={status.HTTP_404_NOT_FOUND: {"model": ErrorResponse}},
)
def delete_reservation(
    reservation_uid: uuid.UUID,
    username: str = Depends(current_username),
    session: Session = Depends(get_db),
) -> Response:
    repository.delete_reservation(session, username, reservation_uid)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
