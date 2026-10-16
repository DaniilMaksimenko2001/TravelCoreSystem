from pydantic import BaseModel

class ClientCreate(BaseModel):
    name: str
    surname: str
    email: str
    phone: str
    passport: str

class ClientRead(BaseModel):
    id: int
    name: str
    surname: str
    email: str
    phone: str
    passport: str