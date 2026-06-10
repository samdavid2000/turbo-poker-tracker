from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class PlayerCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    tags: str | None = None
    notes: str | None = None


class PlayerRead(BaseModel):
    id: int
    user_id: int
    name: str
    tags: str | None = None
    notes: str | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
