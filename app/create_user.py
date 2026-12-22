"""Crée un compte : python -m app.create_user <identifiant> <employee|manager|admin|auditor>"""

import argparse
import getpass

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import audit
from app.config import Settings
from app.db import make_engine
from app.models import Role, User
from app.security import passwords


def main() -> None:
    parser = argparse.ArgumentParser(description="Créer un compte")
    parser.add_argument("username")
    parser.add_argument("role", type=Role, choices=list(Role))
    args = parser.parse_args()
    settings = Settings()
    if settings.demo:
        parser.error("DATABASE_URL n'est pas défini : la base de démonstration est temporaire")
    password = getpass.getpass("Mot de passe (12 caractères minimum) : ")
    if len(password) < 12:
        parser.error("mot de passe trop court")
    with Session(make_engine(settings.database_url)) as db:
        db.add(User(username=args.username, role=args.role, password_hash=passwords.hash(password)))
        try:
            db.flush()
        except IntegrityError:
            raise SystemExit(f"Le compte {args.username} existe déjà.") from None
        audit.record(db, actor="console", action="user.create", target=args.username, allowed=True, detail=args.role)
        db.commit()
    print(f"Compte {args.username} créé ({args.role}).")


if __name__ == "__main__":
    main()
