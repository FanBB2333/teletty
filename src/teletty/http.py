"""Optional FastAPI integration for a terminal fleet."""
from __future__ import annotations

import gzip
import hmac
import html
import json
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, Response
from fastapi.routing import APIRoute
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__, prompts
from .config import APP_NAME, STATIC_DIR, Settings, TelettyError
from .fleet import Fleet

GZIP_THRESHOLD = 4096


def _accepts_gzip(header: str) -> bool:
    accepted = {}
    for entry in header.lower().split(","):
        name, *params = entry.strip().split(";")
        quality = 1.
        for param in params:
            key, _, value = param.strip().partition("=")
            if key.strip() == "q":
                try:
                    quality = float(value)
                except ValueError:
                    quality = 0.
        accepted[name.strip()] = 0 < quality <= 1
    return accepted.get("gzip", accepted.get("*", False))


def packed(request: Request, data, *, status_code=200, headers=None, compress: bool | None = None) -> Response:
    """Pass a negotiated compression choice when the host handles Accept-Encoding."""
    body = json.dumps(jsonable_encoder(data), ensure_ascii=False, separators=(",", ":")).encode()
    headers = dict(headers or {})
    if len(body) >= GZIP_THRESHOLD:
        if compress is None or compress:
            headers["Vary"] = "Accept-Encoding"
        if compress is None:
            compress = _accepts_gzip(request.headers.get("accept-encoding", ""))
        if compress:
            body = gzip.compress(body, 5)
            headers["Content-Encoding"] = "gzip"
    return Response(body, status_code=status_code, media_type="application/json", headers=headers)


class OpenIn(BaseModel):
    argv: list[str] = Field(min_length=1)
    name: str | None = None
    cwd: str | None = None
    env: dict[str, str] | None = None
    backend: str | None = None


class KeyIn(BaseModel):
    keys: list[str] = Field(min_length=1, max_length=32)


class TypeIn(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    paste: bool = False


class SubmitIn(BaseModel):
    text: str


class AnswerIn(BaseModel):
    digest: str
    # Keep the JSON type intact: the answer check rejects booleans and numeric strings with HTTP 400.
    option: object


def router(fleet: Fleet, token: str | None = None, *, app_name=APP_NAME) -> APIRouter:
    messages = fleet.messages

    class FleetRoute(APIRoute):
        def get_route_handler(self):
            route = super().get_route_handler()

            async def handle(request: Request):
                if token:
                    scheme, _, supplied = request.headers.get("authorization", "").partition(" ")
                    if scheme.lower() != "bearer" or not hmac.compare_digest(supplied.encode(), token.encode()):
                        return packed(request, {"detail": messages("unauthorized"), "code": "unauthorized"},
                                      status_code=401, headers={"WWW-Authenticate": "Bearer"})
                try:
                    return await route(request)
                except RequestValidationError:
                    return packed(request, {"detail": messages("invalid_request"), "code": "invalid_request"},
                                  status_code=422)
                except TelettyError as exc:
                    status = {"terminal_not_found": 404, "store_invalid": 500, "store_read": 500, "store_write": 500,
                              "different_host": 409, "herdr_unavailable": 503,
                              "daemon_unreachable": 503, "daemon_start": 503}.get(exc.code, 400)
                    return packed(request, {"detail": str(exc), "code": exc.code},
                                  status_code=getattr(exc, "status", status))

            return handle

    api = APIRouter(prefix="/api", route_class=FleetRoute)

    @api.get("/health")
    def health(request: Request):
        return packed(request, {"ok": True, "app": app_name, "version": __version__})

    @api.get("/backends")
    def backends(request: Request):
        return packed(request, fleet.available())

    @api.get("/terminals")
    def terminals(request: Request):
        return packed(request, {"terminals": fleet.list()})

    @api.post("/terminals")
    def open_terminal(request: Request, body: OpenIn):
        return packed(request, fleet.open(**body.model_dump()))

    @api.get("/terminals/{id}")
    def detail(request: Request, id: str, styled: bool = False, history: bool = False):
        terminal = fleet.terminal(id)
        screen = terminal.screen(history, styled)
        prompt = terminal.prompt() if history else prompts.parse(screen["text"])
        return packed(request, {"terminal": fleet.get(id), **screen, "prompt": prompt})

    @api.get("/screens")
    def screens(request: Request):
        return packed(request, {"screens": fleet.screens()})

    @api.post("/terminals/{id}/keys")
    def named_keys(request: Request, id: str, body: KeyIn):
        fleet.terminal(id).keys(body.keys)
        return packed(request, {"ok": True})

    @api.post("/terminals/{id}/type")
    def type_text(request: Request, id: str, body: TypeIn):
        fleet.terminal(id).type(body.text, body.paste)
        return packed(request, {"ok": True})

    @api.post("/terminals/{id}/submit")
    def submit(request: Request, id: str, body: SubmitIn):
        fleet.terminal(id).submit(body.text)
        return packed(request, {"ok": True})

    @api.post("/terminals/{id}/prompt")
    def answer(request: Request, id: str, body: AnswerIn):
        fleet.terminal(id).answer(body.digest, body.option)
        return packed(request, {"ok": True})

    @api.delete("/terminals/{id}")
    def close(request: Request, id: str):
        fleet.close(id)
        return packed(request, {"ok": True})

    return api


def create_app(fleet: Fleet | None = None, *, settings: Settings | None = None, token: str | None = None,
               static_dir: Path = STATIC_DIR) -> FastAPI:
    settings = settings or Settings.from_env()
    fleet = fleet if fleet is not None else Fleet.from_settings(settings)

    @asynccontextmanager
    async def lifespan(app):
        fleet.reconnect()
        try:
            yield
        finally:
            fleet.shutdown()

    app = FastAPI(title=settings.app_name, version=__version__, lifespan=lifespan)
    app.state.fleet = fleet
    app.include_router(router(fleet, settings.token if token is None else token, app_name=settings.app_name))
    if (Path(static_dir) / "index.html").is_file():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")
    else:
        @app.get("/", response_class=HTMLResponse, include_in_schema=False)
        def index():
            title = html.escape(settings.app_name)
            note = html.escape(settings.messages("web_note"))
            return f'<!doctype html><html lang="en"><meta charset="utf-8"><title>{title}</title><p>{note}</p></html>'
    return app
