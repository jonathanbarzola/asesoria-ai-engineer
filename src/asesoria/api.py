"""HTTP boundary for the single-operator advisor pilot."""

import asyncio
import hmac
import logging
import re
from collections import deque
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter_ns
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import UUID4, BaseModel, ConfigDict, Field, StrictBool
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .advisor import (
    MAX_HISTORY,
    MAX_MESSAGE,
    Advisor,
    ChatDiagnostics,
    ChatResult,
    build_chat_client,
    interaction_id,
)
from .alpaca import AlpacaMCP
from .azure_telemetry import build_azure_telemetry
from .rag import RagIndex
from .settings import AlpacaSettings, APISettings, LLMSettings, TelemetrySettings
from .telemetry import MetricsStore, SQLiteTelemetry, TurnMetrics, Vote
from .trading import OrderDenied, OrderNotFound, Profile, Proposal, TradingService

MAX_SESSIONS = 256
MAX_IN_FLIGHT = 32
MAX_BODY = 16_384
TELEMETRY_TIMEOUT = 0.8
# Upper bound for acquiring the metrics credential before serving; never fails startup.
TELEMETRY_WARMUP_TIMEOUT = 5.0
_FEEDBACK_PATH = re.compile(r"/sessions/[^/]+/interactions/[^/]+/feedback")
_STATIC_ROOT = Path(__file__).with_name("static")
_SHELL_FILES = {
    "/": ("index.html", "text/html"),
    "/assets/chat.css": ("chat.css", "text/css"),
    "/assets/chat.js": ("chat.js", "text/javascript"),
}
_SHELL_HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; "
                              "connect-src 'self'; base-uri 'none'; form-action 'none'; "
                              "frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}
_ENV = object()
logger = logging.getLogger(__name__)


class _SessionRequest(Profile):
    model_config = ConfigDict(extra="forbid")


class _ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    message: str = Field(min_length=1, max_length=MAX_MESSAGE)


class _Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["confirm", "cancel"]
    extended_hours: StrictBool = False


class _Feedback(BaseModel):
    model_config = ConfigDict(extra="forbid")
    vote: Vote


class _Interaction(ChatDiagnostics):
    id: str
    latency_ms: int
    tool_calls: int
    feedback_enabled: bool = False


class _ChatResponse(ChatResult):
    interaction: _Interaction


@dataclass
class _Session:
    profile: Profile
    metrics_partition: str = field(default_factory=lambda: str(uuid4()))
    history: deque[tuple[Literal["user", "assistant"], str]] = field(
        default_factory=lambda: deque(maxlen=MAX_HISTORY),
    )
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    @asynccontextmanager
    async def serialize(self):
        try:
            async with asyncio.timeout(5):
                await self.lock.acquire()
        except TimeoutError:
            raise HTTPException(503, "Sesión ocupada.") from None
        try:
            yield
        finally:
            self.lock.release()


def _token_bytes(token: str | None) -> bytes:
    if not token or len(token) > 512 or not token.isascii() or any(
        char.isspace() or not char.isprintable() for char in token
    ):
        return b""
    return token.encode("ascii")


class _PrivateAPI:
    """Authenticate and bound the request before any private route parses input."""

    def __init__(self, app: ASGIApp, *, owner: FastAPI):
        self.app, self.owner = app, owner
        self.in_flight = 0

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or (
            scope["method"] == "GET" and (scope["path"] == "/healthz" or scope["path"] in _SHELL_FILES)
        ):
            await self.app(scope, receive, send)
            return

        async def private_send(message: Message) -> None:
            if message["type"] == "http.response.start":
                message["headers"] = [*message.get("headers", []), (b"cache-control", b"no-store")]
            await send(message)

        async def reject(status: int, detail: str, headers=None) -> None:
            await JSONResponse({"detail": detail}, status, headers)(scope, receive, private_send)

        expected = getattr(self.owner.state, "api_token", b"")
        auth = [value for name, value in scope["headers"] if name == b"authorization"]
        scheme, _, credential = auth[0].partition(b" ") if len(auth) == 1 else (b"", b"", b"")
        if (
            not expected or scheme.lower() != b"bearer" or len(credential) > 512
            or not hmac.compare_digest(credential, expected)
        ):
            await reject(401, "No autorizado.", {"WWW-Authenticate": "Bearer"})
            return
        if self.in_flight >= MAX_IN_FLIGHT:
            await reject(503, "Servicio ocupado.")
            return

        self.in_flight += 1
        try:
            feedback = scope["method"] == "PUT" and _FEEDBACK_PATH.fullmatch(scope["path"])
            if scope["method"] != "POST" and not feedback:
                await self.app(scope, receive, private_send)
                return
            body = bytearray()
            try:
                async with asyncio.timeout(5):
                    while True:
                        part = await receive()
                        if part["type"] == "http.disconnect":
                            return
                        chunk = part.get("body", b"")
                        if len(body) + len(chunk) > MAX_BODY:
                            await reject(413, "Solicitud demasiado grande.")
                            return
                        body.extend(chunk)
                        if not part.get("more_body", False):
                            break
            except TimeoutError:
                await reject(408, "Tiempo de solicitud agotado.")
                return

            delivered = False

            async def bounded_receive() -> Message:
                nonlocal delivered
                if delivered:
                    return await receive()
                delivered = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}

            await self.app(scope, bounded_receive, private_send)
        finally:
            self.in_flight -= 1


async def _warm_telemetry(store: MetricsStore | None) -> None:
    """Let a cold start keep its first metric: acquire the store's credential before serving."""
    warm = getattr(store, "warm", None)
    if warm is None:
        return
    try:
        async with asyncio.timeout(TELEMETRY_WARMUP_TIMEOUT):
            await warm()
    except Exception:  # Metrics must never block or fail the chat service.
        logger.warning("interaction_metrics_warmup_unavailable")


def create_app(
    *, api_token: str | None | object = _ENV, advisor: Advisor | None = None,
    trading: TradingService | None = None, telemetry: MetricsStore | None = None,
) -> FastAPI:
    """Use environment/lifespan by default, or pass a token and backend fixtures."""
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.sessions = {}
        app.state.advisor = advisor
        app.state.trading = trading
        app.state.telemetry = telemetry
        app.state.api_token = b""
        async with AsyncExitStack() as resources:
            try:
                if api_token is _ENV:
                    settings = APISettings()
                    token = settings.api_token.get_secret_value()
                    if token and not _token_bytes(token):
                        raise ValueError
                    if token and telemetry is None:
                        metrics = TelemetrySettings()
                        if metrics.backend == "sqlite":
                            if metrics.sqlite_path.resolve() in {
                                settings.state_db.resolve(), settings.rag_index.resolve(),
                            }:
                                raise ValueError
                            app.state.telemetry = SQLiteTelemetry(metrics.sqlite_path)
                        elif metrics.backend == "azure_table":
                            app.state.telemetry = build_azure_telemetry(metrics, resources)
                    if token and advisor is None:
                        llm = LLMSettings()
                        client = build_chat_client(llm)
                        resources.push_async_callback(client.client.close)
                        alpaca = AlpacaSettings()
                        key = alpaca.alpaca_key.get_secret_value()
                        secret = alpaca.alpaca_secret.get_secret_value()
                        if bool(key) != bool(secret) or (settings.trade_enabled and not key):
                            raise ValueError
                        market = await resources.enter_async_context(AlpacaMCP(
                            key, secret, trading=settings.trade_enabled,
                            extended_hours=settings.paper_extended_hours,
                        )) if key else None
                        if settings.trade_enabled and market is not None:
                            if settings.state_db.resolve() == settings.rag_index.resolve():
                                raise ValueError
                            settings.state_db.parent.mkdir(parents=True, exist_ok=True)
                            app.state.trading = TradingService(settings.state_db, market)
                        app.state.advisor = Advisor(
                            client, RagIndex(settings.rag_index), market, app.state.trading,
                            secrets=(token, key, secret, llm.azure_key.get_secret_value(),
                                     llm.openai_key.get_secret_value()),
                        )
                else:
                    token = api_token if isinstance(api_token, str) else None
                app.state.api_token = _token_bytes(token)
            except Exception:
                raise RuntimeError("Configuración del piloto no disponible.") from None
            await _warm_telemetry(app.state.telemetry)
            yield

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None,
                  redirect_slashes=False)
    app.add_middleware(_PrivateAPI, owner=app)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, _error: RequestValidationError):
        return JSONResponse({"detail": "Solicitud inválida."}, 422)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_request: Request, error: StarletteHTTPException):
        detail = error.detail if isinstance(error, HTTPException) else {
            404: "Ruta no encontrada.", 405: "Método no permitido.",
        }.get(error.status_code, "Solicitud no disponible.")
        return JSONResponse({"detail": detail}, error.status_code, error.headers)

    def get_session(session_id: str) -> _Session:
        session = app.state.sessions.get(session_id)
        if session is None:
            raise HTTPException(404, "Sesión no encontrada.")
        return session

    @app.get("/healthz")
    async def healthz():
        return {"status": "ok"}

    @app.get("/")
    @app.get("/assets/chat.css")
    @app.get("/assets/chat.js")
    async def shell(request: Request):
        name, media = _SHELL_FILES[request.scope["path"]]
        return FileResponse(_STATIC_ROOT / name, headers=_SHELL_HEADERS, media_type=media)

    @app.post("/sessions", status_code=201)
    async def start_session(body: _SessionRequest):
        if len(app.state.sessions) >= MAX_SESSIONS:
            raise HTTPException(503, "Límite de sesiones alcanzado.")
        session_id = str(uuid4())
        app.state.sessions[session_id] = _Session(Profile(risk=body.risk, budget_usd=body.budget_usd))
        return {"session_id": session_id}

    @app.post("/sessions/{session_id}/chat")
    async def chat(session_id: str, body: _ChatRequest) -> _ChatResponse:
        session = get_session(session_id)
        backend = app.state.advisor
        if backend is None:
            raise HTTPException(503, "Asesor no disponible.")
        async with session.serialize():
            message = backend.redact(body.message).replace(
                app.state.api_token.decode("ascii"), "[redacted]",
            )
            started = perf_counter_ns()
            turn_id = str(uuid4())
            binding = interaction_id.set(turn_id)
            try:
                result = await backend.chat(session_id, session.profile, message,
                                            history=tuple(session.history))
            finally:
                interaction_id.reset(binding)
            if result.diagnostics.outcome != "blocked_input":
                session.history.extend((("user", message), ("assistant", result.answer)))
            interaction = _Interaction(
                **result.diagnostics.model_dump(), id=turn_id,
                latency_ms=(perf_counter_ns() - started) // 1_000_000, tool_calls=len(result.trace),
            )
            if store := app.state.telemetry:
                turn = TurnMetrics(
                    interaction.id, datetime.now(UTC).isoformat(), interaction.intent,
                    interaction.outcome, interaction.input_tokens, interaction.output_tokens,
                    interaction.latency_ms, interaction.tool_calls,
                    sum(event.status != "ok" for event in result.trace), len(result.citations),
                )
                try:
                    async with asyncio.timeout(TELEMETRY_TIMEOUT):
                        await store.record(session.metrics_partition, turn)
                    interaction.feedback_enabled = True
                except Exception:
                    logger.warning("interaction_metrics_unavailable")
            return _ChatResponse(**result.model_dump(), interaction=interaction)

    @app.put("/sessions/{session_id}/interactions/{turn_id}/feedback")
    async def feedback(session_id: str, turn_id: UUID4, body: _Feedback) -> _Feedback:
        session = get_session(session_id)
        store = app.state.telemetry
        if store is None:
            raise HTTPException(503, "No se pudo guardar el voto.")
        async with session.serialize():
            try:
                async with asyncio.timeout(TELEMETRY_TIMEOUT):
                    recorded = await store.vote(session.metrics_partition, str(turn_id), body.vote)
            except Exception:
                logger.warning("interaction_feedback_unavailable")
                raise HTTPException(503, "No se pudo guardar el voto.") from None
            if not recorded:
                raise HTTPException(404, "Interacción no encontrada.")
            return body

    @app.post("/sessions/{session_id}/orders/{order_id}/decision")
    async def decide(session_id: str, order_id: str, body: _Decision) -> Proposal:
        session = get_session(session_id)
        guard = app.state.trading
        if guard is None:
            raise HTTPException(503, "Operaciones simuladas no disponibles.")
        async with session.serialize():
            try:
                return await guard.decide(
                    session_id, order_id, confirm=body.decision == "confirm",
                    profile=session.profile, extended_hours=body.extended_hours,
                )
            except OrderNotFound:
                raise HTTPException(404, "Orden no encontrada.") from None
            except OrderDenied:
                raise HTTPException(409, "Decisión no permitida.") from None
            except Exception:
                logger.warning("paper_decision_unavailable")
                raise HTTPException(503, "No se pudo verificar la decisión; no reintente.") from None

    @app.get("/sessions/{session_id}/orders/{order_id}")
    async def order_status(session_id: str, order_id: str) -> Proposal:
        """The original session/order pair remains usable for reads after a restart."""
        guard = app.state.trading
        if guard is None:
            raise HTTPException(503, "Operaciones simuladas no disponibles.")
        try:
            session = app.state.sessions.get(session_id)
            if session is None:
                return await guard.reconcile(session_id, order_id)
            async with session.serialize():
                return await guard.reconcile(session_id, order_id)
        except (OrderNotFound, OrderDenied):
            raise HTTPException(404, "Orden no encontrada.") from None
        except HTTPException:
            raise
        except Exception:
            logger.warning("paper_status_unavailable")
            raise HTTPException(
                503, "Estado de la orden no verificable; no reintente la compra."
            ) from None

    return app


app = create_app()
