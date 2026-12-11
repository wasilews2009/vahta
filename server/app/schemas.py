from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ScanIn(BaseModel):
    device_id: str = Field(min_length=1, max_length=64)
    uid: str = Field(min_length=4, max_length=40)


class ScanOut(BaseModel):
    status: Literal["wait_key", "issued", "returned", "need_user", "unknown", "blocked", "denied", "error"]
    line1: str
    line2: str


class ManualIssueIn(BaseModel):
    user_id: int
    # Достатньо вказати аудиторію — буде взято перший вільний комплект
    room_id: int | None = None
    key_tag_id: int | None = None
    reason: str | None = Field(default=None, max_length=100)
    comment: str | None = Field(default=None, max_length=500)


class ManualReturnIn(BaseModel):
    log_id: int
    comment: str | None = Field(default=None, max_length=500)


class UserIn(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    short_name: str = Field(min_length=1, max_length=30)
    department: str | None = None
    phone: str | None = None
    category: Literal["staff", "agp"] = "staff"
    is_active: bool = True


class UserPatch(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    short_name: str | None = Field(default=None, min_length=1, max_length=30)
    department: str | None = None
    phone: str | None = None
    category: Literal["staff", "agp"] | None = None
    is_active: bool | None = None


class UserOut(UserIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class RoomIn(BaseModel):
    room_number: str = Field(min_length=1, max_length=30)
    floor: str | None = Field(default=None, max_length=100)
    note: str | None = Field(default=None, max_length=1000)
    restricted: bool = False
    agp_allowed: bool = True
    allowed_user_ids: list[int] = []
    is_active: bool = True


class RoomPatch(BaseModel):
    room_number: str | None = Field(default=None, min_length=1, max_length=30)
    floor: str | None = Field(default=None, max_length=100)
    note: str | None = Field(default=None, max_length=1000)
    restricted: bool | None = None
    agp_allowed: bool | None = None
    allowed_user_ids: list[int] | None = None
    is_active: bool | None = None


class RoomOut(RoomIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class UserTagIn(BaseModel):
    uid: str = Field(min_length=4, max_length=40)
    user_id: int
    tag_type: Literal["card", "sticker"] = "card"


class KeyTagIn(BaseModel):
    uid: str = Field(min_length=4, max_length=40)
    room_id: int
    copy_number: int = Field(default=1, ge=1)


class TagOut(BaseModel):
    kind: Literal["user", "key"]
    id: int
    uid: str
    is_active: bool
    user_id: int | None = None
    tag_type: str | None = None
    room_id: int | None = None
    copy_number: int | None = None
