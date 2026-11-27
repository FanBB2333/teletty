from concurrent.futures import ThreadPoolExecutor

import pytest

from teletty import Fleet, HeadlessBackend, JsonStore, Messages, Settings, TelettyError, Terminal
from teletty.backends import BackendError, TerminalBackend

from .conftest import eventually, fake_argv


@pytest.mark.parametrize("name", ["headless", "tmux", "herdr"])
def test_fleet_host_change_preserves_record(name, short_dir, request):
    from contextlib import ExitStack
    from teletty import Herdr, HerdrBackend, TmuxBackend
    from .fake_herdr import FakeHerdr

    store = JsonStore(short_dir / "registry")
    with ExitStack() as cleanup:
        if name == "herdr":
            fixture = FakeHerdr(short_dir / "a.sock")
            cleanup.callback(fixture.close)
            original = HerdrBackend(Herdr(fixture.server_address))
            other = HerdrBackend(Herdr(short_dir / "b.sock"))
        elif name == "tmux":
            original = request.getfixturevalue("tmux")
            other = TmuxBackend(original.executable, original.socket + "-other", config=original.config)
        else:
            original = request.getfixturevalue("headless")
            other = HeadlessBackend(short_dir / "other")
        fleet = Fleet(store, {name: original})
        id = fleet.open(fake_argv(), backend=name)["id"]
        cleanup.callback(fleet.close, id)
        record = store.get(id)
        changed = Fleet(store, {name: other})
        if name == "herdr":
            assert other.workspaces == {}
        info = changed.get(id)
        assert info["status"] == "unavailable" and "another host" in info["error"]
        assert changed.list() == [info] and changed.screens()[id] == {"error": info["error"]}
        with pytest.raises(TelettyError, match="another host"):
            changed.close(id)
        assert store.get(id) == record and fleet.terminal(id).alive()
        # Existing registries predate this field.
        del record["host"]
        store.put(record)
        assert fleet.get(id)["status"] == "running"
        store.put(record | {"host": None})
        assert fleet.get(id)["status"] == "running"


def test_tmux_socket_name_is_scoped_to_its_directory(tmux, short_dir, monkeypatch):
    store = JsonStore(short_dir / "registry")
    fleet = Fleet(store, {"tmux": tmux})
    info = fleet.open(fake_argv(), backend="tmux")
    handle = store.get(info["id"])["handle"]
    try:
        with monkeypatch.context() as changed:
            changed.setenv("TMUX_TMPDIR", str(short_dir))
            with pytest.raises(TelettyError, match="another host"):
                Fleet(store, {"tmux": tmux}).close(info["id"])
        assert fleet.get(info["id"])["status"] == "running"
    finally:
        tmux.close(handle)


class MemoryBackend(TerminalBackend):
    typing = True

    def __init__(self):
        self.screens = {}
        self.inputs = []
        self.dead = set()
        self.broken = set()

    def open(self, spec):
        id = spec["session"]
        self.screens[id] = "ready"
        return {"id": id}

    def alive(self, handle):
        return handle["id"] not in self.dead

    def state(self, handle):
        return {"status": None if self.alive(handle) else "exited", "seq": None, "since": None}

    def screen(self, handle, colours=False):
        return "earlier\n" + (self.preview(handle) if colours else self.glance(handle))

    def glance(self, handle):
        if handle["id"] in self.broken:
            raise BackendError("Screen unavailable", "unreadable")
        return self.screens[handle["id"]]

    def preview(self, handle):
        return "\x1b[32m" + self.glance(handle) + "\x1b[m"

    def submit(self, handle, text):
        self.inputs.append(("submit", text))

    def keys(self, handle, keys):
        self.inputs.append(("keys", keys))

    def type(self, handle, text, paste=False):
        self.inputs.append(("type", text, paste))

    def close(self, handle):
        self.dead.add(handle["id"])


def test_terminal_reads_and_digest_checked_answers():
    backend = MemoryBackend()
    term = Terminal(backend, backend.open({"session": "fixture"}), messages=Messages({"stale_prompt": "Read again."}))
    backend.screens["fixture"] = "Choose?\n" + "\n".join(f"{i}. Item {i}" for i in range(1, 10))
    assert term.screen()["text"].startswith("Choose?")
    assert term.screen(history=True)["text"].startswith("earlier")
    assert term.preview() == term.screen(styled=True)
    assert term.screen(True, True)["styles"] == [{}, {"fg": "#00bc00"}]
    prompt = term.prompt()
    assert prompt["options"][-1] == {"current": False, "index": 8, "key": "9", "label": "Item 9"}
    assert backend.inputs == []
    term.answer(prompt["digest"], 8)
    assert backend.inputs == [("keys", ["9"])]
    with pytest.raises(TelettyError):
        term.keys(["9"])
    backend.screens["fixture"] = "No dialog"
    with pytest.raises(TelettyError) as stale:
        term.answer(prompt["digest"], 0)
    assert (stale.value.code, str(stale.value)) == ("stale_prompt", "Read again.")
    assert backend.inputs == [("keys", ["9"])]
    term.keys(["space", "enter"])
    term.type("foo")
    term.type("a\nb", paste=True)
    term.submit("submit")
    assert backend.inputs[1:] == [("keys", ["space", "enter"]), ("type", "foo", False), ("type", "a\nb", True),
                                  ("submit", "submit")]
    assert term.attach() is None and term.alive()
    term.close()
    assert term.state()["status"] == "exited"


def test_json_store_atomic_and_shared(tmp_path, monkeypatch):
    path = tmp_path / "registry" / "db.json"
    store = JsonStore(path)
    assert store.get("old") is None and store.all() == []
    store.put({"id": "old", "text": "✓"})
    original = path.read_bytes()

    def fail_replace(*args):
        raise OSError("simulated disk error")

    with monkeypatch.context() as failure:
        failure.setattr("teletty.fleet.os.replace", fail_replace)
        with pytest.raises(TelettyError) as exc:
            store.put({"id": "new"})
        assert exc.value.code == "store_write"
        assert path.read_bytes() == original and store.get("new") is None
        assert {p.name for p in path.parent.iterdir()} == {"db.json", "db.json.lock"}
    assert path.stat().st_mode & 0o777 == 0o600

    def write(i):
        independent = JsonStore(path)
        independent.put({"id": str(i), "text": str(i) * 1000})
        assert independent.get("old") == {"id": "old", "text": "✓"}

    with ThreadPoolExecutor(max_workers=6) as executor:
        list(executor.map(write, range(24)))
    assert len(store.all()) == 25
    store.delete("old")
    assert JsonStore(path).get("old") is None
    path.write_text("invalid")
    with pytest.raises(TelettyError) as exc:
        store.put({"id": "new"})
    assert exc.value.code == "store_invalid" and path.read_text() == "invalid"


def test_registry_reconnect_shutdown_and_live_cli_updates(headless, short_dir):
    path = short_dir / "db.json"
    store = JsonStore(path)
    first = Fleet(store, {"headless": headless})
    initial = first.open(fake_argv(), name="original", cwd=short_dir, env={"SAMPLE": "private-value"})
    id = initial["id"]
    handle = store.get(id)["handle"]
    assert "private-value" not in path.read_text() and "SAMPLE" not in path.read_text()
    assert set(initial) == {"id", "name", "backend", "argv", "cwd", "created", "status", "typing", "attach"}
    assert initial["status"] == "running" and initial["typing"] and initial["attach"] is None
    eventually(lambda: "ready ✓" in first.terminal(id).preview()["text"])
    first.shutdown()
    before = headless._call("ping")
    second = Fleet(JsonStore(path), {"headless": HeadlessBackend(short_dir)})
    assert second.list() == [initial] and second.terminal(id).handle == handle
    assert headless._call("ping") == before
    second.terminal(id).submit("continue")
    eventually(lambda: "⏺ reply continue" in first.screens()[id]["text"])
    with pytest.raises(TelettyError) as unknown:
        second.get("missing")
    assert unknown.value.code == "terminal_not_found"
    second.terminal(id).submit("exit")
    eventually(lambda: first.get(id)["status"] == "exited")
    assert "exited with code 7" in second.screens()[id]["text"]
    second.close(id)
    assert first.list() == [] and second.screens() == {}
    assert headless._call("list")["terms"] == []


def test_store_failure_rolls_back_only_the_new_handle(tmp_path, monkeypatch):
    store = JsonStore(tmp_path / "db")
    backend = MemoryBackend()
    fleet = Fleet(store, {"headless": backend})
    existing = fleet.open(["fixture"])["id"]

    def full(record):
        raise OSError("disk full")

    monkeypatch.setattr(store, "put", full)
    with pytest.raises(OSError, match="disk full"):
        fleet.open(["another"])
    assert len(backend.dead) == 1 and existing not in backend.dead
    assert [info["id"] for info in fleet.list()] == [existing]
    backend.broken.add(existing)
    assert fleet.screens([existing, "missing"]) == {existing: {"error": "Screen unavailable"},
                                                   "missing": {"error": "Terminal not found: missing"}}


def test_settings_and_validation(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.setenv("TELETTY_PORT", "8123")
    monkeypatch.setenv("TELETTY_HERDR_ENABLED", "off")
    monkeypatch.setenv("TELETTY_DAEMON", '["fixture", "-m", "daemon"]')
    s = Settings.from_env()
    assert s.port == 8123 and s.data_dir == tmp_path / "teletty" and not s.herdr_enabled
    assert s.daemon == ("fixture", "-m", "daemon") and s.host == "127.0.0.1"
    assert Settings.from_env(port=42).port == 42
    monkeypatch.setenv("TELETTY_PORT", "invalid")
    with pytest.raises(TelettyError) as exc:
        Settings.from_env()
    assert exc.value.code == "invalid_setting"
    fleet = Fleet(JsonStore(tmp_path / "db"), {"headless": MemoryBackend()})
    for params, code in [({"argv": []}, "bad_argv"), ({"argv": "ls"}, "bad_argv"),
                         ({"argv": [""]}, "bad_argv"), ({"argv": ["a"], "cwd": tmp_path / "none"}, "bad_cwd"),
                         ({"argv": ["a"], "env": {"x=y": ""}}, "bad_env"),
                         ({"argv": ["a"], "backend": "other"}, "unknown_backend")]:
        with pytest.raises(TelettyError) as exc:
            fleet.open(**params)
        assert exc.value.code == code


def test_answer_with_known_liveness(monkeypatch):
    backend = MemoryBackend()
    terminal = Terminal(backend, backend.open({"session": "fixture"}))
    backend.screens["fixture"] = "Choose?\n❯ 1. First\n  2. Second"
    digest = terminal.prompt()["digest"]
    monkeypatch.setattr(backend, "alive", lambda _: pytest.fail("liveness already known"))
    terminal.answer(digest, 1, live=True)
    monkeypatch.setattr(backend, "glance", lambda _: pytest.fail("closed terminal"))
    with pytest.raises(TelettyError) as exc:
        terminal.answer(digest, 0, live=False)
    assert exc.value.code == "stale_prompt" and backend.inputs == [("keys", ["2"])]
