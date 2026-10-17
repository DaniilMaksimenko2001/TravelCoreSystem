from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_db, require_role
from app.core.exceptions import InvalidStateError, NotFoundError
from app.schemas.tour_schema import (
    TourCreate,
    TourLegCreate,
    TourRead,
    TourUpdate,
)
from app.services.tour_service import TourService


router = APIRouter(prefix="/tours", tags=["Tours"])
catalog_access = Depends(require_role("admin", "manager"))
tour_write_access = Depends(require_role("admin", "manager"))


@router.get("", response_model=list[TourRead], dependencies=[catalog_access])
async def list_tours(
    country_id: int | None = Query(default=None, gt=0),
    search: str | None = None,
    min_price: Decimal | None = Query(default=None, ge=0),
    max_price: Decimal | None = Query(default=None, ge=0),
    is_active: bool | None = None,
    tour_type: str | None = Query(default=None, alias="type", pattern="^(hot|custom)$"),
    client_id: int | None = Query(default=None, gt=0),
    hot_only: bool = False,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=100),
    session: Session = Depends(get_db),
) -> list[TourRead]:
    tours = await TourService(session).list(
        country_id=country_id,
        search=search,
        min_price=min_price,
        max_price=max_price,
        is_active=is_active,
        tour_type=tour_type,
        client_id=client_id,
        hot_only=hot_only,
        offset=offset,
        limit=limit,
    )
    return [TourRead.model_validate(tour) for tour in tours]


@router.get("/{tour_id}", response_model=TourRead, dependencies=[catalog_access])
async def get_tour(tour_id: int, session: Session = Depends(get_db)) -> TourRead:
    try:
        tour, seats_available = await TourService(session).get_detail(tour_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    result = TourRead.model_validate(tour)
    if tour.type == "hot":
        result = result.model_copy(update={"seats_available": seats_available})
    return result


@router.post(
    "",
    response_model=TourRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[tour_write_access],
)
async def create_tour(
    data: TourCreate, session: Session = Depends(get_db)
) -> TourRead:
    try:
        tour = await TourService(session).create(data)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvalidStateError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return TourRead.model_validate(tour)


@router.put(
    "/{tour_id}",
    response_model=TourRead,
    dependencies=[tour_write_access],
)
async def update_tour(
    tour_id: int, data: TourUpdate, session: Session = Depends(get_db)
) -> TourRead:
    try:
        tour = await TourService(session).update(tour_id, data)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvalidStateError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return TourRead.model_validate(tour)


@router.delete(
    "/{tour_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[tour_write_access],
)
async def delete_tour(tour_id: int, session: Session = Depends(get_db)) -> Response:
    try:
        await TourService(session).delete(tour_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/{tour_id}/legs", response_model=TourRead)
async def replace_tour_legs(
    tour_id: int,
    legs: list[TourLegCreate],
    session: Session = Depends(get_db),
    _: None = Depends(require_role("admin", "manager")),
) -> TourRead:
    try:
        tour = await TourService(session).replace_legs(tour_id, legs)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvalidStateError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return TourRead.model_validate(tour)
