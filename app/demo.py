"""Données d'exemple de la démonstration."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.models import AuditEntry, Base, Entitlement, Role, User
from app.security import passwords

PASSWORD = "demo"  # noqa: S105  (comptes publics de la démonstration, base jetable)
IDLE = timedelta(minutes=10)
ENTITLEMENTS = [
    ("Comptabilité, lecture", "Consulter les factures et les exports", False),
    ("Dépôt de code, écriture", "Pousser du code sur les dépôts de l'équipe", False),
    ("Base de production", "Se connecter à la base de données de production", True),
]


def reset(engine: Engine, only_if_idle: bool = False) -> None:
    password_hash = passwords.hash(PASSWORD)
    with Session(engine) as db:
        if only_if_idle:
            # Ouvrir la page ne doit pas effacer l'essai en cours d'un autre visiteur.
            last = db.scalar(select(func.max(AuditEntry.at)))
            if last and datetime.now(UTC) - datetime.fromisoformat(last) < IDLE:
                return
        for table in reversed(Base.metadata.sorted_tables):
            db.execute(table.delete())
        db.add_all(User(username=role.value, password_hash=password_hash, role=role) for role in Role)
        db.add_all(Entitlement(name=n, description=d, sensitive=s) for n, d, s in ENTITLEMENTS)
        db.commit()
