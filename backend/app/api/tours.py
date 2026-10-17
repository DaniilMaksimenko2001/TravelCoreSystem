from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_db, require_role
from app.core.exceptions import NotFoundError
from app.schemas.tour_schema import TourCreate, TourRead, TourUpdate
from app.services.tour_service import TourService


router = APIRouter(prefix="/tours", tags=["Tours"])
catalog_access = Depends(require_role("admin", "manager"))
admin_access = Depends(require_role("admin"))


@router.get("", response_model=list[TourRead], dependencies=[catalog_access])
async def list_tours(
    country_id: int | None = Query(default=None, gt=0),
    search: str | None = None,
    min_price: Decimal | None = Query(default=None, ge=0),
    max_price: Decimal | None = Query(default=None, ge=0),
    is_active: bool | None = None,
    session: Session = Depends(get_db),
) -> list[TourRead]:
    tours = await TourService(session).list(
        country_id=country_id,
        search=search,
        min_price=min_price,
        max_price=max_price,
        is_active=is_active,
    )
    return [TourRead.model_validate(tour) for tour in tours]


@router.get("/{tour_id}", response_model=TourRead, dependencies=[catalog_access])
async def get_tour(tour_id: int, session: Session = Depends(get_db)) -> TourRead:
    try:
        tour = await TourService(session).get(tour_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return TourRead.model_validate(tour)


@router.post(
    "",
    response_model=TourRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[admin_access],
)
async def create_tour(
    data: TourCreate, session: Session = Depends(get_db)
) -> TourRead:
    try:
        tour = await TourService(session).create(data)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return TourRead.model_validate(tour)


@router.put(
    "/{tour_id}",
    response_model=TourRead,
    dependencies=[admin_access],
)
async def update_tour(
    tour_id: int, data: TourUpdate, session: Session = Depends(get_db)
) -> TourRead:
    try:
        tour = await TourService(session).update(tour_id, data)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return TourRead.model_validate(tour)


@router.delete(
    "/{tour_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[admin_access],
)
async def delete_tour(tour_id: int, session: Session = Depends(get_db)) -> Response:
    try:
        await TourService(session).delete(tour_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
