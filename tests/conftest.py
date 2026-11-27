import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

import pytest

from teletty.backends import HeadlessBackend, Stopped, TmuxBackend


KEY_BYTES = {
    "enter": b"\r", "esc": b"\x1b", "tab": b"\t", "shift+tab": b"\x1b[Z", "space": b" ", "backspace": b"\x7f",
    "up": b"\x1b[A", "down": b"\x1b[B", "left": b"\x1b[D", "right": b"\x1b[C", "pageup": b"\x1b[5~",
    "pagedown": b"\x1b[6~", "1": b"1", "2": b"2", "3": b"3", "4": b"4", "y": b"y", "n": b"n", "/": b"/",
    "ctrl+c": b"\x03", "ctrl+d": b"\x04", "ctrl+o": b"\x0f", "ctrl+t": b"\x14",
}


def eventually(check, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if result := check():
            return result
        time.sleep(.02)
    result = check()
    assert result
    return result


def fake_argv(*args):
    return [sys.executable, str(Path(__file__).with_name("fake_cli.py")), *map(str, args)]


def spec(directory, *args):
    return {"session": "test", "name": "fixture", "cwd": str(directory), "env": {}, "argv": fake_argv(*args)}


def stop_private_daemon(backend):
    """Only called with sockets created inside this test's private temporary directory."""
    try:
        pid = backend._call("ping")["pid"]
    except Stopped:
        return
    os.kill(pid, signal.SIGTERM)
    eventually(lambda: not backend.path.exists())


@pytest.fixture
def short_dir():
    with tempfile.TemporaryDirectory(prefix="tt-") as path:
        yield Path(path)


@pytest.fixture
def headless(short_dir):
    backend = HeadlessBackend(short_dir)
    try:
        yield backend
    finally:
        stop_private_daemon(backend)


@pytest.fixture(params=["tmux", "headless"])
def transport(request, short_dir):
    if request.param == "headless":
        yield request.getfixturevalue("headless")
        return
    exe = shutil.which("tmux")
    if not exe:
        pytest.skip("tmux is not installed")
    socket = f"teletty-test-{os.getpid()}-{uuid4().hex[:8]}"
    conf = short_dir / "tmux.conf"
    conf.write_text("set -g status off\n")
    backend = TmuxBackend(exe, socket, config=conf, identity_option="@fixture_id")
    try:
        yield backend
    finally:
        subprocess.run([exe, "-L", socket, "-f", str(conf), "kill-server"], capture_output=True)
