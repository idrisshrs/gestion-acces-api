from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from fastapi.security import OAuth2PasswordRequestForm
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, text
from sqlalchemy.orm import Session, joinedload

from app import access, audit, demo
from app.config import Settings
from app.db import PARALLEL_REQUESTS, LimitRequests, get_db, make_engine
from app.models import AccessRequest, AuditEntry, Base, Entitlement, Grant, Role, Status, User
from app.schemas import (
    AuditCheck,
    AuditOut,
    DecisionIn,
    EntitlementIn,
    EntitlementOut,
    GrantOut,
    Id,
    RequestIn,
    RequestOut,
    Token,
    UserOut,
)
from app.security import authenticate, create_token, current_user, require

STATIC = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = app.state.settings
    if not settings.demo:
        app.state.engine = make_engine(settings.database_url)
        yield
        app.state.engine.dispose()
        return
    with TemporaryDirectory(prefix="gestion-acces-", ignore_cleanup_errors=True) as folder:
        app.state.engine = make_engine(f"sqlite:///{(Path(folder) / 'demo.db').as_posix()}")
        Base.metadata.create_all(app.state.engine)
        demo.reset(app.state.engine)
        yield
        app.state.engine.dispose()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    app = FastAPI(
        title="Gestion des accès",
        version="1.0.0",
        description="Demander un droit, le faire valider, le retirer, et garder une trace vérifiable de chaque action.",
        lifespan=lifespan,
    )
    app.state.settings = settings

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    app.add_middleware(LimitRequests, limit=1 if settings.demo else PARALLEL_REQUESTS)

    @app.get("/health", tags=["service"])
    def health(db: Session = Depends(get_db)):
        db.execute(text("SELECT 1"))
        return {"status": "ok", "demo": settings.demo}

    @app.post("/auth/token", tags=["authentification"])
    def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)) -> Token:
        user = authenticate(db, form.username, form.password)
        if user is None:
            raise HTTPException(401, "Identifiant ou mot de passe incorrect", headers={"WWW-Authenticate": "Bearer"})
        return Token(access_token=create_token(user, settings.secret_key, settings.token_minutes))

    @app.get("/me", tags=["authentification"])
    def me(user: User = Depends(current_user)) -> UserOut:
        return user

    @app.get("/entitlements", tags=["droits"], response_model=list[EntitlementOut])
    def list_entitlements(_: User = Depends(current_user), db: Session = Depends(get_db)):
        return db.scalars(select(Entitlement).order_by(Entitlement.id)).all()

    @app.post("/entitlements", tags=["droits"], status_code=201, response_model=EntitlementOut)
    def create_entitlement(
        body: EntitlementIn,
        user: User = Depends(require("entitlement.create", Role.ADMIN)),
        db: Session = Depends(get_db),
    ):
        return access.create_entitlement(db, user, **body.model_dump())

    @app.post("/requests", tags=["demandes"], status_code=201, response_model=RequestOut)
    def create_request(body: RequestIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
        return access.request_access(db, user, body.entitlement_id, body.reason)

    @app.get("/requests", tags=["demandes"], response_model=list[RequestOut])
    def list_requests(
        status: Status | None = None,
        limit: int = Query(50, ge=1, le=100),
        offset: int = Query(0, ge=0, le=100_000),
        user: User = Depends(current_user),
        db: Session = Depends(get_db),
    ):
        """Un employé voit ses demandes ; les autres rôles les voient toutes."""
        query = select(AccessRequest).options(
            joinedload(AccessRequest.user),
            joinedload(AccessRequest.entitlement),
            joinedload(AccessRequest.decided_by),
        )
        if user.role == Role.EMPLOYEE:
            query = query.where(AccessRequest.user_id == user.id)
        if status:
            query = query.where(AccessRequest.status == status)
        return db.scalars(query.order_by(AccessRequest.id.desc()).limit(limit).offset(offset)).all()

    @app.post("/requests/{request_id}/decision", tags=["demandes"], response_model=RequestOut)
    def decide_request(
        request_id: Id,
        body: DecisionIn,
        user: User = Depends(require("request.decide", Role.MANAGER, Role.ADMIN)),
        db: Session = Depends(get_db),
    ):
        return access.decide(db, user, request_id, Status(body.decision))

    @app.get("/grants", tags=["accès"], response_model=list[GrantOut])
    def list_grants(
        limit: int = Query(50, ge=1, le=100),
        offset: int = Query(0, ge=0, le=100_000),
        user: User = Depends(current_user),
        db: Session = Depends(get_db),
    ):
        query = select(Grant).options(joinedload(Grant.user), joinedload(Grant.entitlement))
        if user.role == Role.EMPLOYEE:
            query = query.where(Grant.user_id == user.id)
        return db.scalars(query.order_by(Grant.id).limit(limit).offset(offset)).all()

    @app.delete("/grants/{grant_id}", tags=["accès"], status_code=204)
    def revoke_grant(
        grant_id: Id,
        user: User = Depends(require("grant.revoke", Role.ADMIN)),
        db: Session = Depends(get_db),
    ) -> Response:
        access.revoke(db, user, grant_id)
        return Response(status_code=204)

    @app.get("/audit", tags=["audit"], response_model=list[AuditOut])
    def read_audit(
        limit: int = Query(50, ge=1, le=100),
        offset: int = Query(0, ge=0, le=100_000),
        _: User = Depends(require("audit.read", Role.AUDITOR, Role.ADMIN)),
        db: Session = Depends(get_db),
    ):
        return db.scalars(select(AuditEntry).order_by(AuditEntry.id.desc()).limit(limit).offset(offset)).all()

    @app.get("/audit/verify", tags=["audit"])
    def verify_audit(
        _: User = Depends(require("audit.read", Role.AUDITOR, Role.ADMIN)), db: Session = Depends(get_db)
    ) -> AuditCheck:
        entries, broken_at, last_hash = audit.find_break(db)
        return AuditCheck(valid=broken_at is None, entries=entries, broken_at=broken_at, last_hash=last_hash)

    if settings.demo:

        @app.post("/demo/reset", tags=["service"], status_code=204)
        def reset_demo(only_if_idle: bool = False) -> Response:
            """Remet les données d'exemple. La démonstration est partagée entre les visiteurs."""
            demo.reset(app.state.engine, only_if_idle=only_if_idle)
            return Response(status_code=204)

        @app.get("/", include_in_schema=False)
        def home() -> FileResponse:
            return FileResponse(
                STATIC / "index.html",
                headers={"Content-Security-Policy": "default-src 'self'; img-src data:; frame-ancestors 'none'"},
            )

        app.mount("/static", StaticFiles(directory=STATIC), name="static")

    return app


app = create_app()
