from pydantic import BaseModel, ConfigDict, Field


class TgRequest(BaseModel):
    text: str = Field(min_length=3, max_length=255)

class TgResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    text: str
class BindingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    url: str

class BindingCheckResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    status: bool
