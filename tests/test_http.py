import gzip
import json

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
import pytest

from teletty import Fleet, JsonStore, Messages, Settings
from teletty.http import create_app, packed, router

from .test_fleet import MemoryBackend


@pytest.fixture
def registry(tmp_path):
    backend = MemoryBackend()
    return Fleet(JsonStore(tmp_path / "db.json"), {"headless": backend}), backend


def test_router_all_routes(registry, tmp_path):
    fleet, backend = registry
    app = FastAPI()
    app.include_router(router(fleet, token="test-token"))
    with TestClient(app, headers={"Authorization": "Bearer test-token"}) as c:
        assert c.get("/api/health").json() == {"ok": True, "version": "0.1.0", "app": "teletty"}
        availability = c.get("/api/backends").json()
        assert set(availability) == {"tmux", "headless", "herdr"} and availability["headless"]["ok"]
        assert c.get("/api/terminals").json() == {"terminals": []}
        spec = {"argv": ["fixture", "--test"], "cwd": str(tmp_path), "name": "demo", "env": {"LABEL": "value"}}
        info = c.post("/api/terminals", json=spec).json()
        id = info["id"]
        assert c.get("/api/terminals").json() == {"terminals": [info]}
        path = f"/api/terminals/{id}"
        backend.screens[id] = "Choose?\n❯ 1. First\n  2. Next\nEnter to confirm"
        plain = c.get(path).json()
        assert set(plain) == {"terminal", "text", "prompt"} and plain["terminal"] == info
        digest = plain["prompt"]["digest"]
        styled = c.get(path, params={"styled": 1, "history": 1}).json()
        assert styled["text"] == "earlier\n" + plain["text"] and styled["prompt"] == plain["prompt"]
        assert styled["styles"] == [{}, {"fg": "#00bc00"}]
        for key, payload in (("keys", {"keys": ["tab", "enter"]}), ("type", {"text": "-raw"}),
                             ("type", {"text": "one\ntwo", "paste": True}), ("submit", {"text": "message"}),
                             ("prompt", {"digest": digest, "option": 1})):
            assert c.post(path + "/" + key, json=payload).json() == {"ok": True}
        assert backend.inputs == [("keys", ["tab", "enter"]), ("type", "-raw", False),
                                  ("type", "one\ntwo", True), ("submit", "message"), ("keys", ["2"])]
        for bad in (-1, 2, "1", 1.0, True, None):
            r = c.post(path + "/prompt", json={"digest": digest, "option": bad})
            assert r.status_code == 400 and r.json()["code"] == "bad_option"
        backend.screens[id] = "Changed?\n1. Alpha\n2. Beta"
        r = c.post(path + "/prompt", json={"digest": digest, "option": 0})
        assert r.status_code == 409 and r.json()["code"] == "stale_prompt"
        assert len(backend.inputs) == 5
        for payload in ({"keys": []}, {"keys": ["esc"] * 33}):
            assert c.post(path + "/keys", json=payload).status_code == 422
        assert c.post(path + "/keys", json={"keys": ["9"]}).json()["code"] == "bad_keys"
        for payload in ({"text": ""}, {"text": "x" * 20001}):
            assert c.post(path + "/type", json=payload).status_code == 422
        assert c.post(path + "/type", json={"text": "x" * 20000}).status_code == 200
        broken = c.post("/api/terminals", json={"argv": ["another"]}).json()["id"]
        backend.broken.add(broken)
        screens = c.get("/api/screens").json()["screens"]
        assert screens[broken] == {"error": "Screen unavailable"}
        assert screens[id]["text"] == backend.screens[id] and "lines" in screens[id]
        backend.screens[id] = "字" * 5000
        r = c.get(path, params={"styled": 1}, headers={"Accept-Encoding": "gzip"})
        assert r.headers["Content-Encoding"] == "gzip" and r.json()["text"] == backend.screens[id]
        assert c.delete(path).json() == {"ok": True}
        assert c.get(path).status_code == 404 and c.delete(path).json()["code"] == "terminal_not_found"
        c.delete("/api/terminals/" + broken)
        assert c.get("/api/screens").json() == {"screens": {}}


def test_bearer_auth_covers_every_route_before_validation(registry):
    fleet, _ = registry
    c = TestClient(create_app(fleet, token="secret"))
    routes = [("GET", "/health"), ("GET", "/backends"), ("GET", "/terminals"), ("POST", "/terminals"),
              ("GET", "/terminals/missing"), ("GET", "/screens"), ("DELETE", "/terminals/missing")]
    routes.extend(("POST", "/terminals/missing/" + op) for op in ("keys", "type", "submit", "prompt"))
    for method, path in routes:
        r = c.request(method, "/api" + path, content=b"{")
        assert r.status_code == 401 and r.json()["code"] == "unauthorized"
        assert r.headers["www-authenticate"] == "Bearer"
    for header in ("Bearer wrong", "Basic secret", "Bearer", ""):
        assert c.get("/api/health", headers={"Authorization": header}).status_code == 401
    assert c.get("/api/health", headers={"Authorization": "bearer secret"}).status_code == 200


@pytest.mark.parametrize("size,accept,compressed", [
    (4095, "gzip", False), (4096, "gzip", True), (4096, "br", False),
    (4096, "br, GZip;q=0.5", True), (4096, "gzip;q=0, *;q=1", False),
])
def test_packed_byte_threshold(size, accept, compressed):
    request = Request({"type": "http", "headers": [(b"accept-encoding", accept.encode())]})
    data = {"v": "字" + "x" * (size - len('{"v":"字"}'.encode()))}
    r = packed(request, data)
    assert (r.headers.get("content-encoding") == "gzip") is compressed
    raw = gzip.decompress(r.body) if compressed else r.body
    assert len(raw) == size and json.loads(raw) == data
    assert raw.startswith('{"v":"字'.encode()) and r.media_type == "application/json"


def test_static_files_note_and_lifespan(tmp_path, registry):
    fleet, _ = registry
    folder = tmp_path / "web"
    settings = Settings(messages=Messages({"web_note": "UI <pending>"}))
    with TestClient(create_app(fleet, settings=settings, static_dir=folder)) as c:
        assert "UI &lt;pending&gt;" in c.get("/").text
        id = c.post("/api/terminals", json={"argv": ["fixture"]}).json()["id"]
    assert fleet.get(id)["status"] == "running"
    (folder / "assets").mkdir(parents=True)
    (folder / "index.html").write_text("<title>Fixture</title>")
    (folder / "assets/app.js").write_text("export default 1")
    reopened = Fleet(fleet.store, fleet.backends)
    with TestClient(create_app(reopened, settings=settings, static_dir=folder)) as c:
        assert c.get("/").text == "<title>Fixture</title>"
        assert c.get("/assets/app.js").text == "export default 1"
        assert c.get("/api/terminals").json()["terminals"][0]["id"] == id


def test_server_restart_reconnects_original_pty_and_missing_host(headless, short_dir):
    from .conftest import eventually, fake_argv, stop_private_daemon

    settings = Settings(data_dir=short_dir, herdr_enabled=False)
    with TestClient(create_app(settings=settings)) as c:
        info = c.post("/api/terminals", json={"argv": fake_argv()}).json()
        url = "/api/terminals/" + info["id"]
        eventually(lambda: "ready ✓" in c.get(url).json()["text"])
        daemon = headless._call("ping")
        child = headless._call("list")["terms"][0]["pid"]
    assert headless._call("ping") == daemon
    with TestClient(create_app(settings=settings)) as c:
        assert c.get("/api/terminals").json()["terminals"] == [info]
        assert headless._call("list")["terms"][0]["pid"] == child
        assert c.post(url + "/submit", json={"text": "same process"}).json() == {"ok": True}
        eventually(lambda: "⏺ reply same process" in c.get(url).json()["text"])
    stop_private_daemon(headless)
    with TestClient(create_app(settings=settings)) as c:
        missing, = c.get("/api/terminals").json()["terminals"]
        assert missing["id"] == info["id"] and missing["status"] == "unavailable" and missing["error"]
        assert "error" in c.get("/api/screens").json()["screens"][info["id"]]
        assert c.delete(url).json() == {"ok": True}
    assert not headless.path.exists()


def test_list_http_and_cli_include_unreachable_host(headless, short_dir):
    from .conftest import fake_argv
    from .test_cli import cli

    settings = Settings(data_dir=short_dir, herdr_socket=short_dir / "offline.sock")
    fleet = Fleet.from_settings(settings)
    live = fleet.open(fake_argv())
    try:
        record = fleet.store.get(live["id"]) | {"id": "offline", "backend": "herdr", "handle": {"pane": "fixture"}}
        record.pop("host", None)
        fleet.store.put(record)
        rows = fleet.list()
        assert rows[0] == live and rows[1]["status"] == "unavailable"
        assert rows[1]["id"] == "offline" and rows[1]["error"] and rows[1]["attach"] is None
        with TestClient(create_app(fleet)) as client:
            assert client.get("/api/terminals").json() == {"terminals": rows}
        assert json.loads(cli("ls", "--data-dir", short_dir, "--herdr-socket", settings.herdr_socket).stdout) == rows
    finally:
        fleet.close(live["id"])


@pytest.mark.parametrize("size,compress,encoded", [(5000, False, False), (5000, True, True), (5, True, False)])
def test_packed_host_negotiation(size, compress, encoded):
    request = Request({"type": "http", "headers": [(b"accept-encoding", b"gzip;q=0")]})
    response = packed(request, "x" * size, compress=compress)
    assert response.headers.get("Content-Encoding") == ("gzip" if encoded else None)
    assert response.headers.get("Vary") == ("Accept-Encoding" if encoded else None)
    assert json.loads(gzip.decompress(response.body) if encoded else response.body) == "x" * size
