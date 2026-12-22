"""Règles de gestion des accès."""

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import audit
from app.models import AccessRequest, Entitlement, Grant, Role, Status, User, now
from app.security import refuse


def create_entitlement(db: Session, actor: User, **values) -> Entitlement:
    entitlement = Entitlement(**values)
    db.add(entitlement)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Un droit porte déjà ce nom") from None
    audit.record(db, actor=actor.username, action="entitlement.create", target=entitlement.name, allowed=True)
    db.commit()
    return entitlement


def request_access(db: Session, actor: User, entitlement_id: int, reason: str) -> AccessRequest:
    entitlement = db.get(Entitlement, entitlement_id)
    if entitlement is None:
        raise HTTPException(404, "Droit inconnu")
    if db.scalar(select(Grant.id).where(Grant.user_id == actor.id, Grant.entitlement_id == entitlement_id)):
        raise HTTPException(409, "Vous avez déjà ce droit")
    demand = AccessRequest(user_id=actor.id, entitlement_id=entitlement_id, reason=reason)
    db.add(demand)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Une demande est déjà en attente pour ce droit") from None
    audit.record(db, actor=actor.username, action="request.create", target=entitlement.name, allowed=True)
    db.commit()
    return demand


def decide(db: Session, actor: User, request_id: int, decision: Status) -> AccessRequest:
    demand = db.get(AccessRequest, request_id)
    if demand is None:
        raise HTTPException(404, "Demande inconnue")
    target = f"{demand.entitlement.name} pour {demand.user.username}"
    if demand.user_id == actor.id:
        raise refuse(db, actor, "request.decide", target, "On ne valide pas sa propre demande")
    if demand.entitlement.sensitive and actor.role != Role.ADMIN:
        raise refuse(db, actor, "request.decide", target, "Un droit sensible est validé par un administrateur")

    # Mise à jour conditionnelle : si deux personnes décident en même temps, une seule l'emporte.
    updated = db.execute(
        update(AccessRequest)
        .where(AccessRequest.id == request_id, AccessRequest.status == Status.PENDING)
        .values(status=decision, decided_by_id=actor.id, decided_at=now())
    )
    if updated.rowcount == 0:
        db.rollback()
        raise HTTPException(409, "Cette demande a déjà été traitée")
    if decision == Status.APPROVED:
        db.add(Grant(user_id=demand.user_id, entitlement_id=demand.entitlement_id))
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, "Cette personne a déjà ce droit") from None
    audit.record(db, actor=actor.username, action=f"request.{decision.value}", target=target, allowed=True)
    db.commit()
    return demand


def revoke(db: Session, actor: User, grant_id: int) -> None:
    grant = db.get(Grant, grant_id, with_for_update=True)
    if grant is None:
        raise HTTPException(404, "Accès inconnu")
    target = f"{grant.entitlement.name} pour {grant.user.username}"
    db.delete(grant)
    audit.record(db, actor=actor.username, action="grant.revoke", target=target, allowed=True)
    db.commit()
