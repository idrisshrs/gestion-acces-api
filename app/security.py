from datetime import UTC, datetime, timedelta

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordBearer
from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit
from app.db import get_db
from app.models import Role, User

ALGORITHM = "HS256"
passwords = PasswordHash.recommended()
# Vérifié quand le compte n'existe pas, pour que le temps de réponse ne révèle pas les identifiants valides.
DUMMY_HASH = passwords.hash("compte-inexistant")
bearer = OAuth2PasswordBearer(tokenUrl="/auth/token")


def authenticate(db: Session, username: str, password: str) -> User | None:
    """Vérifie les identifiants et inscrit le résultat au journal si le compte existe."""
    user = None if "\x00" in username else db.scalar(select(User).where(User.username == username))
    password_hash = user.password_hash if user else DUMMY_HASH
    # Argon2 est lent par conception : on rend la connexion à la base pendant le calcul.
    db.rollback()
    valid = passwords.verify(password, password_hash)
    # Un identifiant inconnu n'est pas journalisé : on y trouve parfois un mot de passe tapé dans le mauvais champ.
    if user is None:
        return None
    allowed = valid and user.active
    audit.record(db, actor=user.username, action="auth.login", target="/auth/token", allowed=allowed)
    db.commit()
    return user if allowed else None


def create_token(user: User, secret: str, minutes: int) -> str:
    expires = datetime.now(UTC) + timedelta(minutes=minutes)
    return jwt.encode({"sub": str(user.id), "exp": expires}, secret, algorithm=ALGORITHM)


def current_user(request: Request, token: str = Depends(bearer), db: Session = Depends(get_db)) -> User:
    error = HTTPException(401, "Jeton absent, invalide ou expiré", headers={"WWW-Authenticate": "Bearer"})
    try:
        payload = jwt.decode(
            token,
            request.app.state.settings.secret_key,
            algorithms=[ALGORITHM],
            options={"require": ["exp", "sub"]},
        )
        user = db.get(User, int(payload["sub"]))
    except (jwt.InvalidTokenError, ValueError):
        raise error from None
    # Le rôle et l'état du compte viennent de la base : un compte désactivé perd l'accès sans attendre l'expiration.
    if user is None or not user.active:
        raise error
    return user


def refuse(db: Session, actor: User, action: str, target: str, reason: str) -> HTTPException:
    """Inscrit le refus au journal, puis renvoie l'erreur à lever."""
    audit.record(db, actor=actor.username, action=action, target=target, allowed=False, detail=reason)
    db.commit()
    return HTTPException(403, reason)


def require(action: str, *roles: Role):
    def check(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)) -> User:
        if user.role not in roles:
            raise refuse(db, user, action, request.url.path[:160], "Rôle insuffisant pour cette action")
        return user

    return check
