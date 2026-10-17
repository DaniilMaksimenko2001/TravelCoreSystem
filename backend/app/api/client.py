from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_db, require_role
from app.core.exceptions import AlreadyExistsError, NotFoundError
from app.schemas.client_schema import ClientCreate, ClientRead, ClientUpdate
from app.services.client_service import ClientService


client_router = APIRouter(prefix="/clients")


@client_router.post(
    "",
    response_model=ClientRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_role("admin", "manager"))],
)
async def add_client(
    client_data: ClientCreate, session: Session = Depends(get_db)
) -> ClientRead:
    try:
        client = await ClientService(session).create(client_data)
        return ClientRead.model_validate(client)
    except AlreadyExistsError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@client_router.get(
    "",
    response_model=list[ClientRead],
    dependencies=[Depends(require_role("admin", "manager"))],
)
async def list_clients(session: Session = Depends(get_db)) -> list[ClientRead]:
    clients = await ClientService(session).list()
    return [ClientRead.model_validate(client) for client in clients]


@client_router.get(
    "/{client_id}",
    response_model=ClientRead,
    dependencies=[Depends(require_role("admin", "manager"))],
)
async def get_client(client_id: int, session: Session = Depends(get_db)) -> ClientRead:
    try:
        client = await ClientService(session).get(client_id)
        return ClientRead.model_validate(client)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@client_router.put(
    "/{client_id}",
    response_model=ClientRead,
    dependencies=[Depends(require_role("admin", "manager"))],
)
async def update_client(
    client_id: int,
    client_data: ClientUpdate,
    session: Session = Depends(get_db),
) -> ClientRead:
    try:
        client = await ClientService(session).update(client_id, client_data)
        return ClientRead.model_validate(client)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except AlreadyExistsError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@client_router.delete(
    "/{client_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_role("admin", "manager"))],
)
async def remove_client(client_id: int, session: Session = Depends(get_db)) -> Response:
    try:
        await ClientService(session).delete(client_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
