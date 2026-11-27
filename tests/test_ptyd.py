import hashlib
import json
import multiprocessing
import os
from pathlib import Path
import socket
import sys
import tempfile

import pytest

from teletty import ansi, keys
from teletty.backends import HeadlessBackend, ptyd_socket
from teletty.config import Messages, TelettyError
from teletty.ptyd import IDLE_EXIT, Term
from teletty.vt import Screen

from .conftest import KEY_BYTES, eventually, fake_argv, stop_private_daemon

STATE = {"id", "name", "pid", "alive", "code", "started", "output_at", "bytes", "bracketed", "title"}


def run_decoder_fixture(path):
    from unittest.mock import patch
    from teletty.ptyd import Daemon

    class FixtureScreen(Screen):
        def feed(self, data):
            if b"fixture decode error" in data:
                raise IndexError("fixture decoder failure")
            super().feed(data)

    with patch("teletty.ptyd.Screen", FixtureScreen):
        Daemon(str(path)).serve()


def test_decoder_failure_retains_screen_and_other_terminal(short_dir):
    host = HeadlessBackend(short_dir)
    process = multiprocessing.get_context("spawn").Process(target=run_decoder_fixture, args=(host.path,))
    process.start()
    try:
        eventually(host.path.exists)
        bad, good = [rpc(host.path, "open", argv=fake_argv(), cwd=str(short_dir))["id"] for _ in range(2)]
        for id in (bad, good):
            eventually(lambda: "ready ✓" in rpc(host.path, "screen", id=id)["text"])
        before = rpc(host.path, "screen", id=bad, colours=True)["text"].rstrip("\n")
        rpc(host.path, "paste", id=bad, text="fixture decode error", enter=True)
        failed = eventually(lambda: (r := rpc(host.path, "screen", id=bad, colours=True)) and not r["alive"] and r)
        assert failed["text"].splitlines() == [*before.splitlines(), failed["error"]]
        assert host.state({"id": bad})["status"] == "failed"
        assert rpc(host.path, "keys", id=bad, keys=["enter"])["gone"]
        rpc(host.path, "paste", id=good, text="still here", enter=True)
        eventually(lambda: "reply still here" in rpc(host.path, "screen", id=good)["text"])
        # The renderer's failure must not interrupt a child that may still be doing work.
        assert rpc(host.path, "state", id=bad)["code"] is None
        assert rpc(host.path, "ping") == {"ok": True, "pid": process.pid, "terms": 2}
        for id in (bad, good):
            rpc(host.path, "close", id=id)
    finally:
        if process.is_alive():
            process.terminate()
        process.join(5)
        assert not process.is_alive()


def test_malformed_open_matches_documented_wire_reply(headless):
    headless.ensure()
    reply = rpc(headless.path, "open")  # no argv
    assert reply == {"ok": False, "message": "Invalid request."}
    design = Path(__file__).resolve().parents[1] / "docs/design.md"
    assert json.dumps(reply, separators=(",", ":")) in design.read_text()


def test_multibyte_socket_boundary(short_dir, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(short_dir))
    capacity = 108 if sys.platform.startswith("linux") else 104
    for length in (capacity - 1, capacity, capacity + 2):
        count = length - len(os.fsencode(short_dir / "ptyd.sock")) - 1
        folder = short_dir / ("é" * (count // 2) + "x" * (count % 2))
        direct = folder / "ptyd.sock"
        assert len(str(direct)) < 100 and len(os.fsencode(direct)) == length
        folder.mkdir()
        path = ptyd_socket(folder, "fixture")
        digest = hashlib.sha256(str(direct).encode()).hexdigest()[:16]
        assert path == (direct if length < capacity else short_dir / f"fixture-{os.getuid()}" / (digest + ".sock"))
        with socket.socket(socket.AF_UNIX) as sock:
            sock.bind(str(path))


def rpc(path, op, **params):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(3)
        sock.connect(str(path))
        sock.sendall(json.dumps({"op": op, **params}).encode() + b"\n")
        with sock.makefile("rb") as reply:
            line = reply.readline()
            assert line.endswith(b"\n") and reply.read() == b""
            return json.loads(line)


@pytest.mark.parametrize("bracketed,application", [(True, True), (False, False)])
def test_wire_end_to_end(headless, short_dir, bracketed, application):
    headless.ensure()
    path = headless.path
    ping = rpc(path, "ping")
    assert ping == {"ok": True, "pid": ping["pid"], "terms": 0}
    capture = short_dir / "input"
    options = ["--record-only", "--capture", str(capture)]
    options += ["--app-arrows"] if application else []
    options += [] if bracketed else ["--no-bracket"]
    started = rpc(path, "open", argv=fake_argv(*options), cwd=str(short_dir), name="reader", rows=4, cols=32)
    assert started.keys() == STATE | {"ok"} and started["ok"]
    id = started["id"]
    assert started["pid"] > 0 and started["name"] == "reader" and started["alive"] and started["code"] is None
    try:
        eventually(lambda: "ready ✓" in rpc(path, "screen", id=id)["text"])
        state = rpc(path, "state", id=id)
        assert state.keys() == STATE | {"ok"} and state["bracketed"] is bracketed and state["title"] == "fixture"
        assert state["bytes"] > 0 and state["output_at"] >= state["started"]
        assert rpc(path, "list") == {"ok": True, "terms": [{k: state[k] for k in STATE}]}
        assert rpc(path, "ping")["terms"] == 1
        plain = rpc(path, "screen", id=id, history=True)
        coloured = rpc(path, "screen", id=id, colours=True)
        assert plain.keys() == coloured.keys() == STATE | {"ok", "text"}
        rendered = ansi.render(coloured["text"])
        assert rendered["text"] == plain["text"] and len(rendered["styles"]) == 2
        body = "one\r\ntwo"
        assert rpc(path, "paste", id=id, text=body, enter=False) == {"ok": True}
        begin, end = (b"\x1b[200~", b"\x1b[201~") if bracketed else (b"", b"")
        expected = begin + b"one\ntwo" + end
        eventually(lambda: capture.read_bytes() == expected)
        assert rpc(path, "paste", id=id, text="x\x1b[201~y", enter=True) == {"ok": True}
        expected += begin + (b"xy" if bracketed else b"x\x1b[201~y") + end + b"\r"
        eventually(lambda: capture.read_bytes() == expected)
        assert keys.PUBLIC == KEY_BYTES.keys()
        assert rpc(path, "keys", id=id, keys=[*KEY_BYTES, "9", "字"]) == {"ok": True}
        for name, encoded in KEY_BYTES.items():
            if application and name in ("up", "down", "left", "right"):
                encoded = encoded.replace(b"[", b"O")
            expected += encoded
        expected += "9字".encode()
        eventually(lambda: capture.read_bytes() == expected)
        bad = rpc(path, "keys", id=id, keys=["invalid"])
        assert set(bad) == {"ok", "message"} and not bad["ok"]
        assert rpc(path, "bad", id=id) == {"ok": False, "message": "Unknown operation: bad"}
    finally:
        assert rpc(path, "close", id=id) == {"ok": True}
    assert rpc(path, "list") == {"ok": True, "terms": []}
    for op in ("state", "screen", "keys", "paste", "close"):
        assert rpc(path, op, id=id) == {"ok": False, "gone": True, "message": "The terminal session has exited."}


def test_exited_entry_retains_screen_and_rejects_input(headless):
    headless.ensure()
    r = rpc(headless.path, "open", argv=[sys.executable, "-c", "print('done'); raise SystemExit(3)"])
    id = r["id"]
    eventually(lambda: not rpc(headless.path, "state", id=id)["alive"])
    assert rpc(headless.path, "state", id=id)["code"] == 3
    assert "done\n\n[process exited with code 3]" in rpc(headless.path, "screen", id=id)["text"]
    assert rpc(headless.path, "keys", id=id, keys=["enter"])["gone"]
    assert rpc(headless.path, "paste", id=id, text="late")["gone"]
    assert rpc(headless.path, "list")["terms"][0]["id"] == id
    rpc(headless.path, "close", id=id)


def test_long_path_custom_namespace_and_boundary(short_dir, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(short_dir))
    size = 99 - len(str(short_dir / "ptyd.sock")) - 1
    path = short_dir / ("x" * size)
    assert len(str(path / "ptyd.sock")) == 99
    assert ptyd_socket(path, "unit") == path / "ptyd.sock"
    path = short_dir / ("x" * (size + 1))
    digest = hashlib.sha256(str(path / "ptyd.sock").encode()).hexdigest()[:16]
    expected = short_dir / f"unit-{os.getuid()}" / (digest + ".sock")
    assert ptyd_socket(path, "unit") == expected
    assert expected.parent.stat().st_mode & 0o777 == 0o700
    backend = HeadlessBackend(path, namespace="unit")
    try:
        backend.ensure()
        assert rpc(expected, "ping")["terms"] == 0
        assert expected.with_suffix(".sock.lock").exists()
    finally:
        stop_private_daemon(backend)


def test_timing_and_custom_version(monkeypatch):
    term = Term.__new__(Term)
    term.timed, term.alive, term.messages, term.error = [], True, Messages(), None
    replies = []
    term.screen = Screen(reply=replies.append, term_name="Fixture")
    term.screen.feed(b"\x1b[>q")
    assert replies == ["\x1bP>|Fixture\x1b\\"]
    monkeypatch.setattr("teletty.ptyd.time.monotonic", lambda: 50)
    term.paste("input", True)
    term.keys(["a", "b"])
    assert [data for _, data in term.timed] == [b"input", b"\r", b"a", b"b"]
    assert [at for at, _ in term.timed] == pytest.approx([50, 50.1, 50.13, 50.16])
    assert IDLE_EXIT == 600


def test_public_keys():
    keys.validate(list(KEY_BYTES))
    for bad in ([], ["yes"], ["9"], ["Enter"], ["esc"] * 33, [False], [{}], "1", None):
        with pytest.raises(TelettyError) as exc:
            keys.validate(bad, Messages({"bad_keys": "Pick a key."}))
        assert exc.value.code == "bad_keys" and str(exc.value) == "Pick a key."
