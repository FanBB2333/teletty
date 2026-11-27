import json
import os
from pathlib import Path
import shlex

import pytest

from teletty import Terminal, ansi
from teletty.backends import BackendError, HeadlessBackend, TmuxBackend, binary

from .conftest import KEY_BYTES, eventually, spec


def test_interactive_transport(transport, short_dir):
    startup = short_dir / "startup.json"
    handle = transport.open(spec(short_dir, "--startup", startup) | {"env": {"TEST_VALUE": "first"}})
    term = Terminal(transport, handle)
    try:
        eventually(lambda: "ready ✓" in term.screen()["text"])
        start = json.loads(startup.read_text())
        assert start["tty"] and Path(start["cwd"]).samefile(short_dir)
        assert start["env"]["TEST_VALUE"] == "first"
        styled = term.preview()
        assert ansi.THEME == styled["theme"]
        assert any({"b": True, "fg": "#00bc00"} == s for s in styled["styles"])
        term.submit("hello\nworld")
        eventually(lambda: "⏺ reply hello|world" in term.screen(history=True)["text"])
        term.type("-rf")
        term.type(" one\ntwo", paste=True)
        term.keys(["enter"])
        eventually(lambda: "⏺ reply -rf one|two" in term.preview()["text"])
        term.submit("dialog")
        prompt = eventually(term.prompt)
        term.answer(prompt["digest"], 1)
        eventually(lambda: "selected 2" in term.screen()["text"])
        term.keys(["esc"])
        eventually(lambda: "stopped" in term.screen()["text"])
        transport.keys(handle, ["9", "enter"])
        eventually(lambda: "⏺ reply 9" in term.screen()["text"])
        assert term.alive() and term.state()["status"] is None
        if isinstance(transport, TmuxBackend):
            assert set(handle) == {"session", "window", "pane", "identity"}
            assert shlex.split(term.attach())[1:3] == ["-L", transport.socket]
            assert transport.call("show-options", "-pv", "-t", handle["pane"], "@fixture_id").stdout.strip() == handle["identity"]
            foreign = handle | {"identity": "different"}
            assert not transport.alive(foreign)
            transport.close(foreign)
            with pytest.raises(BackendError):
                transport.submit(foreign, "wrong pane")
        else:
            assert set(handle) == {"id", "pid", "session", "name"}
            assert term.attach() is None
        term.submit("exit")
        eventually(lambda: not term.alive())
        assert term.state()["status"] == "exited"
        assert "ready ✓" in term.screen(history=True, styled=True)["text"] or "selected 2" in term.screen()["text"]
        with pytest.raises(BackendError) as gone:
            term.type("late")
        assert gone.value.code == "terminal_exited"
    finally:
        term.close()
    assert not term.alive()


def test_windows_in_one_session_have_separate_environments(transport, short_dir):
    handles = []
    try:
        for label in ("first", "second"):
            startup = short_dir / label
            h = transport.open(spec(short_dir, "--startup", startup) | {"name": label, "env": {"TEST_VALUE": label}})
            handles.append(h)
            eventually(lambda: "ready ✓" in transport.glance(h))
            assert json.loads(startup.read_text())["env"]["TEST_VALUE"] == label
        transport.close(handles.pop(0))
        assert transport.alive(handles[0])
    finally:
        for h in handles:
            transport.close(h)


def test_binary_exclusions_and_symlinks(tmp_path, monkeypatch):
    shim, real = tmp_path / "cmux.app/Contents/bin", tmp_path / "real"
    for folder in (shim, real):
        folder.mkdir(parents=True)
        exe = folder / "tool"
        exe.write_text("#!/bin/sh\nexit 0\n")
        exe.chmod(0o755)
    (real / "alias").symlink_to(shim / "tool")
    monkeypatch.setenv("PATH", os.pathsep.join(map(str, (shim, real))))
    assert binary("tool") == str(real / "tool")
    assert binary("tool", str(shim / "tool")) is None
    assert binary("alias") is None
    assert binary("tool", exclude=()) == str(shim / "tool")
    assert binary("tool", exclude=lambda path: "cmux.app" in path.parts) == str(real / "tool")


def test_headless_environment_and_custom_launcher(headless, short_dir, monkeypatch):
    # A shim records the exact launcher arguments, then execs the requested module.
    import sys
    launcher = short_dir / "launch.py"
    log = short_dir / "args.json"
    launcher.write_text("import json, os, sys\nfrom pathlib import Path\n"
                        f"Path({str(log)!r}).write_text(json.dumps(sys.argv[1:]))\n"
                        "os.execv(sys.executable, [sys.executable, '-m', 'teletty.ptyd', *sys.argv[1:]])\n")
    host = HeadlessBackend(short_dir, cols=88, rows=12, daemon=[sys.executable, str(launcher)],
                           daemon_args=["--exit-note", "finished({code})"])
    monkeypatch.setenv("ITERM_TEST", "outer")
    monkeypatch.setenv("TMUX", "outer")
    startup = short_dir / "startup.json"
    handle = host.open(spec(short_dir, "--startup", startup))
    try:
        eventually(lambda: "ready ✓" in host.glance(handle))
        info = json.loads(startup.read_text())
        assert info["env"] == {"TERM": "xterm-256color", "COLORTERM": "truecolor", "TMUX": None,
                               "ITERM_TEST": None, "TEST_VALUE": None}
        assert info["size"] == [88, 12]
        assert json.loads(log.read_text()) == [str(headless.path), "--log", str(short_dir / "ptyd.log"),
                                               "--exit-note", "finished({code})"]
        host.submit(handle, "exit")
        eventually(lambda: "finished(7)" in host.glance(handle))
    finally:
        host.close(handle)


def test_transport_keys_and_literal_punctuation(transport, short_dir):
    capture = short_dir / "bytes"
    handle = transport.open(spec(short_dir, "--capture", capture, "--record-only"))
    try:
        eventually(lambda: "ready ✓" in transport.glance(handle))
        if isinstance(transport, TmuxBackend):
            assert transport.call("show-options", "-gv", "status").stdout.strip() == "off"
        transport.keys(handle, list(KEY_BYTES))
        expected = b"".join(KEY_BYTES.values())
        eventually(lambda: capture.read_bytes() == expected)
        transport.keys(handle, ["5", "9", "字", ";"])
        expected += "59字;".encode()
        eventually(lambda: capture.read_bytes() == expected)
        transport.type(handle, "a literal;")
        eventually(lambda: capture.read_bytes() == expected + b"a literal;")
    finally:
        transport.close(handle)
