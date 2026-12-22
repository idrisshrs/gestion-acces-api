from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import DateTime, Enum, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Role(StrEnum):
    EMPLOYEE = "employee"
    MANAGER = "manager"
    ADMIN = "admin"
    AUDITOR = "auditor"


class Status(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


def text_enum(enum: type[StrEnum]) -> Enum:
    return Enum(enum, native_enum=False, length=20, values_callable=lambda e: [m.value for m in e])


def now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(text_enum(Role))
    active: Mapped[bool] = mapped_column(default=True)


class Entitlement(Base):
    """Un droit que l'on peut demander, par exemple « Comptabilité, lecture »."""

    __tablename__ = "entitlements"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    description: Mapped[str] = mapped_column(String(200))
    sensitive: Mapped[bool] = mapped_column(default=False)


class AccessRequest(Base):
    __tablename__ = "access_requests"
    __table_args__ = (
        # La base elle-même interdit deux demandes en attente pour le même droit, même envoyées en même temps.
        Index(
            "uq_pending_request",
            "user_id",
            "entitlement_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
            sqlite_where=text("status = 'pending'"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    entitlement_id: Mapped[int] = mapped_column(ForeignKey("entitlements.id"))
    reason: Mapped[str] = mapped_column(String(200))
    status: Mapped[Status] = mapped_column(text_enum(Status), default=Status.PENDING)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    decided_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship(foreign_keys=user_id)
    entitlement: Mapped[Entitlement] = relationship()
    decided_by: Mapped[User | None] = relationship(foreign_keys=decided_by_id)


class Grant(Base):
    """Un droit actif. Le retrait supprime la ligne ; l'historique reste dans le journal d'audit."""

    __tablename__ = "grants"
    __table_args__ = (UniqueConstraint("user_id", "entitlement_id", name="uq_grant"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    entitlement_id: Mapped[int] = mapped_column(ForeignKey("entitlements.id"))
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    user: Mapped[User] = relationship()
    entitlement: Mapped[Entitlement] = relationship()


class AuditEntry(Base):
    __tablename__ = "audit_entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Texte ISO et non DateTime : l'empreinte doit se recalculer à l'identique sur SQLite et PostgreSQL.
    at: Mapped[str] = mapped_column(String(40))
    actor: Mapped[str] = mapped_column(String(50))
    action: Mapped[str] = mapped_column(String(40))
    target: Mapped[str] = mapped_column(String(160))
    allowed: Mapped[bool]
    detail: Mapped[str] = mapped_column(String(200), default="")
    previous_hash: Mapped[str] = mapped_column(String(64), unique=True)
    hash: Mapped[str] = mapped_column(String(64), unique=True)
