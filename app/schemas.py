from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from app.models import Role, Status


def no_nul(value: str) -> str:
    if "\x00" in value:  # refusé par PostgreSQL
        raise ValueError("caractère interdit")
    return value


Id = Annotated[int, Field(ge=1, le=2**31 - 1)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=80), AfterValidator(no_nul)]
Sentence = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=5, max_length=200), AfterValidator(no_nul)
]


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Token(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105


class UserOut(Out):
    id: int
    username: str
    role: Role


class EntitlementIn(BaseModel):
    name: Name
    description: Sentence
    sensitive: bool = False


class EntitlementOut(EntitlementIn, Out):
    id: int


class RequestIn(BaseModel):
    entitlement_id: Id
    reason: Sentence


class DecisionIn(BaseModel):
    decision: Literal["approved", "rejected"]


class RequestOut(Out):
    id: int
    user: UserOut
    entitlement: EntitlementOut
    reason: str
    status: Status
    created_at: datetime
    decided_by: UserOut | None
    decided_at: datetime | None


class GrantOut(Out):
    id: int
    user: UserOut
    entitlement: EntitlementOut
    granted_at: datetime


class AuditOut(Out):
    id: int
    at: str
    actor: str
    action: str
    target: str
    allowed: bool
    detail: str
    hash: str


class AuditCheck(BaseModel):
    valid: bool
    entries: int
    broken_at: int | None
    last_hash: str
