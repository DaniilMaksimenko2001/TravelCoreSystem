from pydantic import BaseModel, ConfigDict, Field, field_validator


class CountryCreate(BaseModel):
    name: str = Field(max_length=100)
    code: str = Field(min_length=2, max_length=3, pattern=r"^[A-Za-z]{2,3}$")

    @field_validator("code")
    @classmethod
    def uppercase_code(cls, value: str) -> str:
        return value.upper()


class CountryUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=100)
    code: str | None = Field(
        default=None, min_length=2, max_length=3, pattern=r"^[A-Za-z]{2,3}$"
    )

    @field_validator("code")
    @classmethod
    def uppercase_code(cls, value: str | None) -> str | None:
        return value.upper() if value is not None else None


class CountryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    code: str


class CountryPage(BaseModel):
    items: list[CountryRead]
    total: int
    page: int
    size: int
