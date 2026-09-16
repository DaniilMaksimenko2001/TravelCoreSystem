from fastapi import APIRouter
from app.schemas.client_schema import ClientCreate
from app.services.client_service import (
    add_client_service,
    list_clients_service,
    delete_client_service
)

client_router = APIRouter(prefix="/clients")

@client_router.post("")
async def add_client(client: ClientCreate):
    return await add_client_service(client.clientname)

@client_router.get("")
async def list_clients():
    return await list_clients_service()

@client_router.delete("/{client_id}")
async def remove_client(client_id: int):
    await delete_client_service(client_id)
    return {"status": "deleted"}

