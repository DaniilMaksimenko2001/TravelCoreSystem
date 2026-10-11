from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.core.exceptions import AlreadyExistsError, NotFoundError
from app.core.dependencies import get_db, require_role
from app.schemas.country_schema import (
    CountryCreate,
    CountryPage,
    CountryRead,
    CountryUpdate,
)
from app.services.country_service import CountryService


router = APIRouter(prefix="/countries", tags=["Countries"])


@router.get("", response_model=CountryPage)
async def list_countries(
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    search: str | None = None,
    session: Session = Depends(get_db),
) -> CountryPage:
    """List countries with pagination and optional name search."""
    countries, total = await CountryService(session).list(
        skip=(page - 1) * size, limit=size, search=search
    )
    return CountryPage(
        items=[CountryRead.model_validate(country) for country in countries],
        total=total,
        page=page,
        size=size,
    )


@router.get("/{country_id}", response_model=CountryRead)
async def get_country(
    country_id: int, session: Session = Depends(get_db)
) -> CountryRead:
    """Get a country by ID."""
    try:
        return await CountryService(session).get(country_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post(
    "",
    response_model=CountryRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_role("admin"))],
)
async def create_country(
    country_data: CountryCreate, session: Session = Depends(get_db)
) -> CountryRead:
    """Create a country; administrators only."""
    try:
        return await CountryService(session).create(country_data)
    except AlreadyExistsError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.put(
    "/{country_id}",
    response_model=CountryRead,
    dependencies=[Depends(require_role("admin"))],
)
async def update_country(
    country_id: int,
    country_data: CountryUpdate,
    session: Session = Depends(get_db),
) -> CountryRead:
    """Update a country; administrators only."""
    try:
        return await CountryService(session).update(country_id, country_data)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except AlreadyExistsError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.delete(
    "/{country_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_role("admin"))],
)
async def delete_country(
    country_id: int, session: Session = Depends(get_db)
) -> Response:
    """Delete a country; administrators only."""
    try:
        await CountryService(session).delete(country_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
