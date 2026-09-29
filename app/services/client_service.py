from sqlalchemy.exc import IntegrityError
from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool
from app.repositories.client_repository import (
    create_client,
    get_clients,
    delete_client
)

async def add_client_service(name: str, surname: str, email: str, phone: str, passport: str):
    try:
        return await run_in_threadpool(create_client, name, surname, email, phone, passport)
    except IntegrityError:
        raise HTTPException(status_code=409, detail="Клиент с таким паспортом уже существует",)

async def list_clients_service():
    return await run_in_threadpool(get_clients)

async def delete_client_service(client_id: int):
    return await run_in_threadpool(delete_client, client_id)
