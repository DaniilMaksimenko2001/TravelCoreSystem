from fastapi import APIRouter, Depends

from app.schemas.client_schema import ClientCreate, ClientRead
from app.services.client_service import add_client_service, list_clients_service, delete_client_service
from app.core.dependencies import require_role


client_router = APIRouter(prefix="/clients")


@client_router.post("",response_model=ClientRead, status_code=201, dependencies=[Depends(require_role("admin", "manager"))])
async def add_client(client: ClientCreate):
    return await add_client_service(**client.model_dump())


@client_router.get("", response_model=list[ClientRead], dependencies=[Depends(require_role("admin","manager"))])
async def list_clients():
    return await list_clients_service()


@client_router.delete("/{client_id}", dependencies=[Depends(require_role("admin", "manager"))])
async def remove_client(client_id: int):
    await delete_client_service(client_id)
    return {"status": "deleted"}
