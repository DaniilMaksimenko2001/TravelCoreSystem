from starlette.concurrency import run_in_threadpool
from app.repositories.client_repository import (
    create_client,
    get_clients,
    delete_client
)

async def add_client_service(clientname: str):
    return await run_in_threadpool(create_client, clientname)

async def list_clients_service():
    return await run_in_threadpool(get_clients)

async def delete_client_service(client_id: int):
    return await run_in_threadpool(delete_client, client_id)
