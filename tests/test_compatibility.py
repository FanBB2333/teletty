"""Opt-in wire compatibility with an independently launched Papertown daemon."""
import os
from pathlib import Path
import signal
import subprocess

import pytest

from teletty import HeadlessBackend, Terminal
from teletty.backends import Stopped

from .conftest import eventually, spec


@pytest.mark.skipif(not os.environ.get("TELETTY_PAPERTOWN_SERVER"), reason="TELETTY_PAPERTOWN_SERVER is unset")
def test_current_papertown_daemon(short_dir):
    server = Path(os.environ["TELETTY_PAPERTOWN_SERVER"]).resolve()
    python = server / ".venv" / "bin" / "python"
    assert python.is_file() and (server / "papertown" / "ptyd.py").is_file()
    # A replacement launcher cannot succeed if open() fails to recognise the already-running daemon.
    host = HeadlessBackend(short_dir, daemon=[str(short_dir / "no-launcher")])
    env = os.environ | {"PYTHONPATH": str(server), "PYTHONDONTWRITEBYTECODE": "1"}
    subprocess.run([str(python), "-m", "papertown.ptyd", str(host.path), "--log", str(short_dir / "compat.log")],
                   env=env, cwd=short_dir, start_new_session=True, stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10, check=True)

    def ping():
        try:
            return host._call("ping")
        except Stopped:
            return None

    pid = eventually(ping)["pid"]
    try:
        program = Terminal(host, host.open(spec(short_dir)))
        try:
            eventually(lambda: "ready ✓" in program.screen()["text"])
            styled = program.screen(history=True, styled=True)
            assert "ready ✓" in styled["text"] and {"fg": "#00bc00", "b": True} in styled["styles"]
            assert "\x1b" not in program.screen()["text"]
            program.type("two\nlines", paste=True)
            program.keys(["enter"])
            eventually(lambda: "⏺ reply two|lines" in program.preview()["text"])
            program.submit("hello")
            eventually(lambda: "⏺ reply hello" in program.screen()["text"])
            assert host._call("ping") == {"ok": True, "pid": pid, "terms": 1}
        finally:
            program.close()
        assert host._call("list")["terms"] == []
    finally:
        os.kill(pid, signal.SIGTERM)
        eventually(lambda: not host.path.exists())
