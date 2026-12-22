"""Journal d'audit chaîné : chaque ligne contient l'empreinte de la précédente."""

import hashlib
import json
from datetime import UTC, datetime

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models import AuditEntry

GENESIS = "0" * 64
LOCK_ID = 7_201_936


def compute_hash(entry: AuditEntry) -> str:
    fields = [
        entry.previous_hash,
        entry.at,
        entry.actor,
        entry.action,
        entry.target,
        entry.allowed,
        entry.detail,
    ]
    return hashlib.sha256(json.dumps(fields, ensure_ascii=False).encode()).hexdigest()


def record(db: Session, *, actor: str, action: str, target: str, allowed: bool, detail: str = "") -> None:
    """Ajoute une ligne sans valider la transaction : l'action et sa trace réussissent ou échouent ensemble."""
    if db.get_bind().dialect.name == "postgresql":
        # Un seul ajout à la fois, sinon deux lignes pourraient suivre la même. Libéré en fin de transaction.
        db.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": LOCK_ID})
    last = db.scalar(select(AuditEntry.hash).order_by(AuditEntry.id.desc()).limit(1))
    entry = AuditEntry(
        at=datetime.now(UTC).isoformat(timespec="milliseconds"),
        actor=actor,
        action=action,
        target=target,
        allowed=allowed,
        detail=detail,
        previous_hash=last or GENESIS,
    )
    entry.hash = compute_hash(entry)
    db.add(entry)
    db.flush()


def find_break(db: Session) -> tuple[int, int | None, str]:
    """Relit tout le journal. Renvoie le nombre de lignes valides, la première ligne fausse et la dernière empreinte."""
    previous, count = GENESIS, 0
    for entry in db.scalars(select(AuditEntry).order_by(AuditEntry.id).execution_options(yield_per=500)):
        if entry.previous_hash != previous or entry.hash != compute_hash(entry):
            return count, entry.id, previous
        previous, count = entry.hash, count + 1
    return count, None, previous
