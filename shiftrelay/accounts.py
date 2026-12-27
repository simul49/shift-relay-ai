"""Password authentication, revocable browser sessions and workspace membership."""

import hashlib
import hmac
import secrets
from collections import OrderedDict, deque
from dataclasses import dataclass
from threading import BoundedSemaphore, Lock
from time import monotonic
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints, field_validator
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .config import Settings
from .database import (
    Database,
    Invitation,
    Login,
    Membership,
    User,
    Workspace,
    create_workspace,
    now_ms,
)
from .schemas import Name
from .service import Problem

HOUR = 3_600_000
DAY = 24 * HOUR
PASSWORDS = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
HASH_SLOTS = BoundedSemaphore(2)
Username = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=3,
        max_length=30,
        pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*$",
        to_lower=True,
    ),
]
Secret = Annotated[SecretStr, Field(min_length=1, max_length=128)]
NewPassword = Annotated[SecretStr, Field(min_length=12, max_length=128)]


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class Credentials(Form):
    username: Username
    password: Secret


class Registration(Credentials):
    name: Name
    password: NewPassword
    workspace: Name
    demo: bool = Field(False, strict=True)

    @field_validator("password")
    @classmethod
    def reject_blank(cls, value):
        return check_password_input(value)


class Recovery(Form):
    username: Username
    code: Secret
    new_password: NewPassword


class PasswordChange(Form):
    password: Secret
    new_password: NewPassword


class RoomChoice(Form):
    workspace_id: int = Field(gt=0, strict=True)


class NewRoom(Form):
    name: Name
    demo: bool = Field(False, strict=True)


class RoomSettings(Form):
    name: Name
    site_contact: str = Field(default="", max_length=140, pattern=r"^[^\r\n]*$")


class InvitationCode(Form):
    code: Secret


class MemberName(Form):
    username: Username


def check_password_input(value: SecretStr):
    if len(value.get_secret_value().strip()) < 12:
        raise ValueError("Use at least 12 characters excluding outer spaces.")
    return value


def fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def create_hash(password: SecretStr) -> str:
    try:
        check_password_input(password)
    except ValueError as exc:
        raise Problem(str(exc), 422) from exc
    with HASH_SLOTS:
        return PASSWORDS.hash(password.get_secret_value())


def password_matches(encoded: str, password: SecretStr) -> bool:
    with HASH_SLOTS:
        try:
            return PASSWORDS.verify(encoded, password.get_secret_value())
        except (InvalidHashError, VerificationError):
            return False


class RateLimit:
    """Memory-bounded request limits for a single API process."""

    def __init__(self):
        self.buckets = OrderedDict()
        self.lock = Lock()

    def check(self, key, maximum: int, seconds: int = 60):
        now = monotonic()
        with self.lock:
            bucket = self.buckets.setdefault(key, deque())
            self.buckets.move_to_end(key)
            while bucket and bucket[0] <= now - seconds:
                bucket.popleft()
            if len(bucket) >= maximum:
                raise Problem("Too many requests. Wait a moment and try again.", 429)
            bucket.append(now)
            if len(self.buckets) > 12_000:
                self.buckets.popitem(last=False)


@dataclass(frozen=True)
class Identity:
    user: User
    room: Workspace
    session: Login

    @property
    def owner(self) -> bool:
        return self.room.owner_id == self.user.id

    @property
    def operator(self) -> str:
        return "@" + self.user.username

    def require_owner(self):
        if not self.owner:
            raise Problem("Only the workspace owner can do that.", 403)


def view(room: Workspace, user: User):
    return {
        "id": room.id,
        "name": room.name,
        "role": "owner" if room.owner_id == user.id else "operator",
        "demo": room.demo,
    }


class Accounts:
    def __init__(self, db: Database, settings: Settings):
        self.db = db
        self.settings = settings
        self.limits = RateLimit()
        self.cookie = "__Host-shiftrelay" if settings.public_origin else "shiftrelay_session"
        self.dummy_hash = None

    def start(self):
        self.dummy_hash = create_hash(SecretStr(secrets.token_urlsafe(24)))

    def remote(self, request: Request):
        # The bundled public reverse proxy overwrites X-Real-IP. Its upstream port is private.
        if self.settings.public_origin:
            return request.headers.get("x-real-ip", "unknown")
        return request.client.host if request.client else "unknown"

    def issue(self, db: Session, user: User, room: Workspace, response: Response) -> Login:
        token = secrets.token_urlsafe(32)
        ttl = self.settings.session_hours * 3600
        now = now_ms()
        db.execute(delete(Login).where(Login.expires_at <= now))
        db.execute(delete(Invitation).where(Invitation.expires_at <= now))
        old = list(
            db.scalars(
                select(Login.digest)
                .where(Login.user_id == user.id)
                .order_by(Login.expires_at.desc())
                .offset(9)
            )
        )
        if old:
            db.execute(delete(Login).where(Login.digest.in_(old)))
        session = Login(
            digest=fingerprint(token),
            user_id=user.id,
            workspace_id=room.id,
            expires_at=now + ttl * 1000,
        )
        db.add(session)
        response.set_cookie(
            self.cookie,
            token,
            httponly=True,
            secure=bool(self.settings.public_origin),
            samesite="strict",
            max_age=ttl,
            path="/",
        )
        return session

    def resolve(self, request: Request, check_scope: bool = True) -> Identity:
        token = request.cookies.get(self.cookie)
        if not token or len(token) > 100:
            raise Problem("Sign in to continue.", 401)
        with self.db.transaction() as db:
            row = db.execute(
                select(User, Workspace, Login)
                .select_from(Login)
                .join(User, User.id == Login.user_id)
                .join(Workspace, Workspace.id == Login.workspace_id)
                .join(
                    Membership,
                    (Membership.user_id == User.id) & (Membership.workspace_id == Workspace.id),
                )
                .where(Login.digest == fingerprint(token), Login.expires_at > now_ms())
            ).first()
            if row is None:
                raise Problem("Your session expired. Please sign in again.", 401)
            identity = Identity(*row)
            if (
                check_scope
                and request.headers.get("x-relay-workspace")
                != f"{identity.user.id}/{identity.room.id}"
            ):
                raise Problem("Your account or workspace has changed. Refresh to continue.", 412)
            return identity

    def current(self, request: Request) -> Identity:
        return self.resolve(request)

    def profile(self, db: Session, user: User, session: Login):
        rooms = db.scalars(
            select(Workspace)
            .join(Membership)
            .where(Membership.user_id == user.id)
            .order_by(Workspace.id)
        )
        return {
            "user": {"id": user.id, "username": user.username, "name": user.name},
            "workspace_id": session.workspace_id,
            "workspaces": [view(room, user) for room in rooms],
            "expires_at": session.expires_at,
        }

    def router(self):
        router = APIRouter(prefix="/api", tags=["Accounts and workspaces"])

        @router.get("/auth/session")
        def session(request: Request):
            try:
                identity = self.resolve(request, False)
            except Problem as exc:
                if exc.status != 401:
                    raise
                return {
                    "user": None,
                    "registration_open": self.settings.registration_open,
                    "default_demo": self.settings.demo,
                }
            with self.db.transaction() as db:
                return self.profile(db, identity.user, identity.session)

        @router.post("/auth/register", status_code=201)
        def register(data: Registration, request: Request, response: Response):
            if not self.settings.registration_open:
                raise Problem("Registration is closed on this server.", 403)
            self.limits.check(("register", self.remote(request)), 8, 600)
            encoded = create_hash(data.password)
            recovery = secrets.token_urlsafe(24)
            try:
                with self.db.transaction(write=True) as db:
                    user = User(
                        username=data.username,
                        name=data.name,
                        password_hash=encoded,
                        recovery_hash=fingerprint(recovery),
                    )
                    db.add(user)
                    db.flush()
                    room = create_workspace(
                        db, user, data.workspace, data.demo, self.settings.site_contact
                    )
                    session = self.issue(db, user, room, response)
                    return {**self.profile(db, user, session), "recovery_code": recovery}
            except IntegrityError as exc:
                raise Problem("That username is unavailable. Choose another one.") from exc

        @router.post("/auth/login")
        def login(data: Credentials, request: Request, response: Response):
            remote = self.remote(request)
            self.limits.check(("login", remote), 30, 60)
            self.limits.check(("credential", remote, data.username), 10, 300)
            with self.db.transaction() as db:
                encoded = db.scalar(
                    select(User.password_hash).where(User.username == data.username)
                )
            if not password_matches(encoded or self.dummy_hash, data.password) or not encoded:
                raise Problem("Username or password is incorrect.", 401)
            with self.db.transaction(write=True) as db:
                user = db.scalar(
                    select(User)
                    .where(User.username == data.username, User.password_hash == encoded)
                    .with_for_update()
                )
                if not user:
                    raise Problem("Please sign in again.", 401)
                room = db.scalar(
                    select(Workspace).where(Workspace.owner_id == user.id).order_by(Workspace.id)
                )
                session = self.issue(db, user, room, response)
                return self.profile(db, user, session)

        @router.post("/auth/logout")
        def logout(request: Request, response: Response):
            token = request.cookies.get(self.cookie, "")
            with self.db.transaction(write=True) as db:
                db.execute(delete(Login).where(Login.digest == fingerprint(token)))
            response.delete_cookie(
                self.cookie,
                path="/",
                secure=bool(self.settings.public_origin),
                httponly=True,
                samesite="strict",
            )
            return {"signed_out": True}

        def change_credentials(
            username: str,
            old_hash: str | None,
            code: str | None,
            new_password: SecretStr,
            response: Response,
        ):
            encoded = create_hash(new_password)
            recovery = secrets.token_urlsafe(24)
            with self.db.transaction(write=True) as db:
                user = db.scalar(select(User).where(User.username == username).with_for_update())
                if (
                    user is None
                    or (old_hash and old_hash != user.password_hash)
                    or (code and not hmac.compare_digest(fingerprint(code), user.recovery_hash))
                ):
                    raise Problem("The account details or recovery code are incorrect.", 400)
                user.password_hash = encoded
                user.recovery_hash = fingerprint(recovery)
                db.execute(delete(Login).where(Login.user_id == user.id))
                room = db.scalar(
                    select(Workspace).where(Workspace.owner_id == user.id).order_by(Workspace.id)
                )
                session = self.issue(db, user, room, response)
                return {**self.profile(db, user, session), "recovery_code": recovery}

        @router.post("/auth/password")
        def password(
            data: PasswordChange, response: Response, identity: Identity = Depends(self.current)
        ):
            self.limits.check(("password", identity.user.id), 6, 300)
            if not password_matches(identity.user.password_hash, data.password):
                raise Problem("Check your current password.", 400)
            return change_credentials(
                identity.user.username,
                identity.user.password_hash,
                None,
                data.new_password,
                response,
            )

        @router.post("/auth/recover")
        def recover(data: Recovery, request: Request, response: Response):
            self.limits.check(("recovery", self.remote(request)), 6, 600)
            code = data.code.get_secret_value().strip()
            if not code:
                raise Problem("Enter your recovery code.", 400)
            return change_credentials(data.username, None, code, data.new_password, response)

        def switch_to(db: Session, identity: Identity, room_id: int):
            session = db.get(Login, identity.session.digest)
            if not session or not db.get(Membership, (identity.user.id, room_id)):
                raise Problem("Workspace unavailable.", 404)
            session.workspace_id = room_id
            return self.profile(db, identity.user, session)

        @router.post("/workspaces/switch")
        def switch(data: RoomChoice, identity: Identity = Depends(self.current)):
            with self.db.transaction(write=True) as db:
                return switch_to(db, identity, data.workspace_id)

        @router.post("/workspaces/create", status_code=201)
        def create(data: NewRoom, identity: Identity = Depends(self.current)):
            self.limits.check(("create", identity.user.id), 10, 3600)
            with self.db.transaction(write=True) as db:
                owned = list(
                    db.scalars(
                        select(Workspace.id).where(Workspace.owner_id == identity.user.id).limit(10)
                    )
                )
                if len(owned) >= 10:
                    raise Problem("Each account can own up to 10 workspaces.", 409)
                room = create_workspace(
                    db, identity.user, data.name, data.demo, self.settings.site_contact
                )
                return switch_to(db, identity, room.id)

        @router.get("/workspaces/current")
        def team(identity: Identity = Depends(self.current)):
            with self.db.transaction() as db:
                members = db.scalars(
                    select(User)
                    .join(Membership)
                    .where(Membership.workspace_id == identity.room.id)
                    .order_by(User.username)
                )
                return {
                    "name": identity.room.name,
                    "site_contact": identity.room.site_contact,
                    "topic": identity.room.topic
                    if identity.owner and not identity.room.demo
                    else None,
                    "members": [
                        {
                            "username": m.username,
                            "name": m.name,
                            "owner": m.id == identity.room.owner_id,
                        }
                        for m in members
                    ],
                }

        @router.post("/workspaces/settings")
        def update(data: RoomSettings, identity: Identity = Depends(self.current)):
            identity.require_owner()
            with self.db.transaction(write=True) as db:
                room = db.get(Workspace, identity.room.id)
                room.name = data.name
                room.site_contact = data.site_contact.strip()
                return self.profile(db, identity.user, identity.session)

        @router.post("/workspaces/invite", status_code=201)
        def invite(identity: Identity = Depends(self.current)):
            identity.require_owner()
            self.limits.check(("invite", identity.user.id), 30, 3600)
            code = secrets.token_urlsafe(24)
            expires = now_ms() + DAY
            with self.db.transaction(write=True) as db:
                db.execute(delete(Invitation).where(Invitation.workspace_id == identity.room.id))
                db.add(
                    Invitation(
                        digest=fingerprint(code), workspace_id=identity.room.id, expires_at=expires
                    )
                )
            return {"code": code, "expires_at": expires}

        @router.post("/workspaces/revoke")
        def revoke(identity: Identity = Depends(self.current)):
            identity.require_owner()
            with self.db.transaction(write=True) as db:
                db.execute(delete(Invitation).where(Invitation.workspace_id == identity.room.id))
            return {"revoked": True}

        @router.post("/workspaces/join")
        def join(data: InvitationCode, identity: Identity = Depends(self.current)):
            self.limits.check(("join", identity.user.id), 12, 300)
            with self.db.transaction(write=True) as db:
                invitation = db.scalar(
                    select(Invitation)
                    .where(
                        Invitation.digest == fingerprint(data.code.get_secret_value().strip()),
                        Invitation.expires_at > now_ms(),
                    )
                    .with_for_update()
                )
                if invitation is None:
                    raise Problem("This invitation is invalid or expired.", 400)
                room_id = invitation.workspace_id
                if db.get(Membership, (identity.user.id, room_id)):
                    raise Problem("You already belong to this workspace.")
                db.add(Membership(user_id=identity.user.id, workspace_id=room_id))
                db.delete(invitation)
                db.flush()
                return switch_to(db, identity, room_id)

        @router.post("/workspaces/remove")
        def remove(data: MemberName, identity: Identity = Depends(self.current)):
            identity.require_owner()
            with self.db.transaction(write=True) as db:
                member = db.scalar(select(User).where(User.username == data.username))
                if (
                    not member
                    or member.id == identity.user.id
                    or not (link := db.get(Membership, (member.id, identity.room.id)))
                ):
                    raise Problem("This member cannot be removed.", 409)
                db.delete(link)
                db.execute(
                    delete(Login).where(
                        Login.user_id == member.id, Login.workspace_id == identity.room.id
                    )
                )
            return {"removed": True}

        return router
