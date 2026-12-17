from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_db, require_role
from app.core.exceptions import AlreadyExistsError, NotFoundError
from app.schemas.hotel_schema import HotelCreate, HotelPage, HotelRead, HotelUpdate
from app.services.hotel_service import HotelService


router = APIRouter(prefix="/hotels", tags=["Hotels"])
hotel_access = Depends(require_role("admin", "manager"))


@router.get("", response_model=HotelPage, dependencies=[hotel_access])
async def list_hotels(
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    country_id: int | None = Query(default=None, gt=0),
    search: str | None = None,
    city: str | None = None,
    is_active: bool | None = None,
    session: Session = Depends(get_db),
) -> HotelPage:
    hotels, total = await HotelService(session).list(
        country_id=country_id,
        search=search,
        city=city,
        is_active=is_active,
        skip=(page - 1) * size,
        limit=size,
    )
    return HotelPage(
        items=[HotelRead.model_validate(hotel) for hotel in hotels],
        total=total,
        page=page,
        size=size,
    )


@router.get("/{hotel_id}", response_model=HotelRead, dependencies=[hotel_access])
async def get_hotel(hotel_id: int, session: Session = Depends(get_db)) -> HotelRead:
    try:
        hotel = await HotelService(session).get(hotel_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return HotelRead.model_validate(hotel)


@router.post(
    "",
    response_model=HotelRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[hotel_access],
)
async def create_hotel(
    data: HotelCreate, session: Session = Depends(get_db)
) -> HotelRead:
    try:
        hotel = await HotelService(session).create(data)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except AlreadyExistsError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return HotelRead.model_validate(hotel)


@router.put(
    "/{hotel_id}",
    response_model=HotelRead,
    dependencies=[hotel_access],
)
async def update_hotel(
    hotel_id: int, data: HotelUpdate, session: Session = Depends(get_db)
) -> HotelRead:
    try:
        hotel = await HotelService(session).update(hotel_id, data)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except AlreadyExistsError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return HotelRead.model_validate(hotel)


@router.delete(
    "/{hotel_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[hotel_access],
)
async def deactivate_hotel(
    hotel_id: int, session: Session = Depends(get_db)
) -> Response:
    try:
        await HotelService(session).deactivate(hotel_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
