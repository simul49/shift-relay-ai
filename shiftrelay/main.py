from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, File, Form, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from starlette.concurrency import run_in_threadpool

from .accounts import Accounts, Identity
from .config import Settings
from .database import Database
from .deepseek import check_connection, generate
from .intake import interpret
from .monitor import MonitorPool
from .mqtt import Subscriber
from .safety import hazard_in
from .schemas import (
    AssistantQuestion,
    IncidentReport,
    IncidentUpdate,
    Language,
    Note,
    NoteText,
    Reading,
    Review,
    SignOff,
)
from .service import Problem
from .voice import MAX_BYTES, Speech


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    database = Database(settings.database_url)
    accounts = Accounts(database, settings)
    subscriber = Subscriber(settings, database)
    pool = MonitorPool(database, settings, subscriber)
    voice = Speech(settings)
    Member = Annotated[Identity, Depends(accounts.current)]

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        database.initialize()
        accounts.start()
        subscriber.start()
        pool.start()
        try:
            yield
        finally:
            pool.stop()
            subscriber.stop()
            database.close()

    app = FastAPI(
        title="ShiftRelay AI",
        version="0.4.0",
        lifespan=lifespan,
        docs_url=None if settings.public_origin else "/docs",
        redoc_url=None,
        openapi_url=None if settings.public_origin else "/openapi.json",
    )
    app.state.accounts = accounts
    app.state.pool = pool
    app.state.speech = voice
    app.state.subscriber = subscriber
    app.include_router(accounts.router())

    @app.exception_handler(Problem)
    async def problem_handler(request: Request, exc: Problem):
        return JSONResponse({"detail": str(exc)}, status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError):
        # Strip submitted values from validation errors, especially passwords and recovery codes.
        item = exc.errors()[0]
        field = str(item["loc"][-1]) if len(item["loc"]) > 1 else "request"
        name = (
            field.replace("_", " ").capitalize()
            if field
            in {
                "username",
                "name",
                "password",
                "new_password",
                "code",
                "workspace",
                "text",
                "site_contact",
            }
            else "Input"
        )
        return JSONResponse({"detail": f"{name} — {item['msg']}"}, status_code=422)

    @app.middleware("http")
    async def boundary(request: Request, call_next):
        path = request.url.path
        if path.startswith("/api/") and request.method not in ("GET", "HEAD"):
            origin = request.headers.get("origin")
            allowed = settings.public_origin or str(request.base_url).rstrip("/")
            if (
                request.headers.get("x-shiftrelay") != "1"
                or request.headers.get("sec-fetch-site") == "cross-site"
                or (origin and origin != allowed)
            ):
                return JSONResponse(
                    {"detail": "Open ShiftRelay on its own site and try again."},
                    status_code=403,
                )
            raw = request.headers.get("content-length", "")
            limit = {"/api/transcribe": MAX_BYTES + 32768, "/api/assistant": 225_280}.get(
                path, 32_768
            )
            if not raw.isdecimal() or len(raw) > 12 or int(raw) > limit:
                return JSONResponse(
                    {"detail": "Use a request within the upload size limit."}, status_code=413
                )
            if path == "/api/transcribe":
                # Reject unauthenticated multipart bodies before upload parsing.
                try:
                    await run_in_threadpool(accounts.current, request)
                except Problem as exc:
                    return await problem_handler(request, exc)
        result = await call_next(request)
        if path.startswith("/api/") or path in ("/", "/index.html", "/help-sw.js"):
            result.headers["Cache-Control"] = "no-store"
        result.headers["X-Content-Type-Options"] = "nosniff"
        result.headers["Referrer-Policy"] = "no-referrer"
        result.headers["X-Frame-Options"] = "DENY"
        result.headers["Permissions-Policy"] = "camera=(), geolocation=(), microphone=(self)"
        if path not in ("/docs", "/docs/oauth2-redirect"):
            result.headers["Content-Security-Policy"] = (
                "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; "
                "object-src 'none'; connect-src 'self'; form-action 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'"
            )
        return result

    @app.get("/api/ready")
    def ready():
        with database.transaction() as db:
            db.execute(text("SELECT 1"))
        return {"status": "ok"}

    @app.get("/api/health")
    def health(user: Member):
        return {
            "status": "ok",
            "demo": user.room.demo,
            "mqtt": "disabled" if user.room.demo else subscriber.status,
            "voice": voice.available,
            "voice_model": settings.whisper_model + " + Bangla small" if voice.available else None,
            "ollama": settings.ollama_model,
            "deepseek": settings.deepseek_model if settings.deepseek_key() else None,
            "stale_minutes": settings.stale_minutes,
            "site_contact": user.room.site_contact,
            "database": database.engine.dialect.name,
        }

    @app.get("/api/shift")
    def dashboard(user: Member):
        monitor = pool.for_room(user.room)
        data = monitor.station.board()
        data["monitor"] = monitor.inspect(data)
        return data

    @app.get("/api/monitor")
    def watch(user: Member):
        monitor = pool.for_room(user.room)
        return monitor.inspect(monitor.station.board())

    @app.post("/api/assistant")
    def assistant(data: AssistantQuestion, user: Member):
        accounts.limits.check(("chat", user.user.id), 30)
        room_settings = settings.model_copy(update={"demo": user.room.demo})
        return generate(data, room_settings, database, user.user.id, lambda: dashboard(user))

    @app.post("/api/assistant/check")
    def check_assistant(user: Member):
        accounts.limits.check(("check-assistant", user.user.id), 3)
        accounts.limits.check(("check-assistant", "server"), 12)
        return {"status": check_connection(settings)}

    @app.post("/api/incidents")
    def incident(data: IncidentReport, user: Member):
        accounts.limits.check(("incident", user.user.id), 30)
        return pool.for_room(user.room).station.report_incident(
            data.model_copy(update={"operator": user.operator})
        )

    @app.post("/api/incidents/{report_id}/updates", status_code=201)
    def incident_update(report_id: int, data: IncidentUpdate, user: Member):
        return pool.for_room(user.room).station.update_incident(
            report_id, data.model_copy(update={"operator": user.operator})
        )

    @app.post("/api/interpret")
    def preview(data: NoteText, user: Member):
        accounts.limits.check(("preview", user.user.id), 90)
        state, method = interpret(data, settings)
        return {"state": state, "method": method, "hazard": hazard_in(data.text)}

    @app.post("/api/notes", status_code=201)
    def add_note(data: Note, user: Member):
        accounts.limits.check(("notes", user.user.id), 60)
        return pool.for_room(user.room).station.note(
            data.model_copy(update={"operator": user.operator})
        )

    @app.post("/api/readings")
    def add_demo_reading(data: Reading, user: Member):
        if not user.room.demo:
            raise Problem("The simulator is restricted to practice workspaces.", 403)
        accounts.limits.check(("readings", user.user.id), 120)
        return pool.for_room(user.room).station.reading(data, "demo", user.operator)

    @app.post("/api/observations")
    def observe(data: Reading, user: Member):
        if user.room.demo:
            raise Problem("Use the simulator in practice workspaces.", 403)
        accounts.limits.check(("readings", user.user.id), 120)
        return pool.for_room(user.room).station.reading(data, "manual", user.operator)

    @app.post("/api/transcribe")
    async def transcribe(
        user: Member, audio: UploadFile = File(...), language: Language = Form(...)
    ):
        accounts.limits.check(("voice", user.user.id), 6)
        raw = await audio.read(MAX_BYTES + 1)
        await audio.close()
        if len(raw) > MAX_BYTES:
            raise Problem("Use a recording under 8 MB.", 413)
        return {
            "text": await run_in_threadpool(voice.transcribe, raw, language),
            "language": language,
        }

    @app.post("/api/reviews", status_code=201)
    def review(data: Review, user: Member):
        return pool.for_room(user.room).station.review(
            data.model_copy(update={"operator": user.operator})
        )

    @app.post("/api/handovers", status_code=201)
    def sign_off(data: SignOff, user: Member):
        accounts.limits.check(("sign", user.user.id), 20)
        return pool.for_room(user.room).station.sign_off(
            data.model_copy(update={"operator": user.operator})
        )

    @app.get("/api/handovers")
    def history(user: Member):
        return pool.for_room(user.room).station.history()

    @app.get("/api/handovers/{shift_id}")
    def archive(shift_id: int, user: Member):
        return pool.for_room(user.room).station.report(shift_id)

    if (settings.web_dir / "index.html").is_file():
        app.mount("/", StaticFiles(directory=settings.web_dir, html=True), name="web")
    return app


app = create_app()
