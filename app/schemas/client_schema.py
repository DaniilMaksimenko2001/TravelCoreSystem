from pydantic import BaseModel

class ClientCreate(BaseModel):
    clientname: str

class ClientRead(BaseModel):
    id: int
    clientname: str
