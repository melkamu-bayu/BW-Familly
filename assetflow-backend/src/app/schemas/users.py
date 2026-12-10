import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field


class RoleOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None = None
    permissions: list[str] = []


class UserOut(BaseModel):
    id: uuid.UUID
    full_name: str
    email: EmailStr
    phone: str | None
    role: str
    active: bool
    last_login_at: datetime | None
    created_at: datetime | None
    locked: bool = False
    status: str = "active"          # active | inactive | suspended | deleted
    suspended_at: datetime | None = None
    suspension_reason: str | None = None
    deleted_at: datetime | None = None


class UserDetail(UserOut):
    active_sessions: int = 0
    failed_login_attempts: int = 0
    password_changed_at: datetime | None = None
    deleted_by: str | None = None
    is_self: bool = False
    recent_activity: list[dict] = []


class SuspendIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


class DeleteUserIn(BaseModel):
    confirm_email: str = Field(min_length=3, max_length=150)
    reason: str = Field(min_length=3, max_length=300)


class UserCreate(BaseModel):
    full_name: str = Field(min_length=1, max_length=150)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=30)
    role: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=128)


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=150)
    phone: str | None = Field(default=None, max_length=30)
    role: str | None = Field(default=None, min_length=1, max_length=50)
    active: bool | None = None


class PasswordReset(BaseModel):
    new_password: str = Field(min_length=1, max_length=128)


class AuditLogOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID | None
    user_email: str | None = None
    actor_name: str | None = None
    actor_role: str | None = None
    module: str | None = None
    entity_name: str | None = None
    request_id: str | None = None
    ip_address: str | None = None
    result: str | None = None
    entity_type: str
    entity_id: uuid.UUID
    action: str
    previous_value: dict | None
    new_value: dict | None
    created_at: datetime


class AuditLogPage(BaseModel):
    items: list[AuditLogOut]
    total: int
    page: int
    per_page: int
