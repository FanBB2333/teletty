import json
import os
from pathlib import Path
import subprocess
import sys

from teletty import HeadlessBackend
from teletty.config import STORE_FILE

from .conftest import eventually, fake_argv
from .test_ptyd import rpc


def cli(*args, env=None, check=True):
    executable = Path(sys.executable).with_name("teletty")
    return subprocess.run([str(executable), *map(str, args)], capture_output=True, text=True,
                          check=check, timeout=10, env=env)


def test_local_commands_share_a_store(headless, short_dir):
    # Every call is a fresh process. No HTTP server is involved.
    base = ["--data-dir", str(short_dir)]
    env = os.environ | {"TELETTY_DATA_DIR": str(short_dir), "TELETTY_HERDR_ENABLED": "0"}
    id = cli(*base, "open", "--backend", "headless", "--name", "unit", "--cwd", short_dir, "--",
             *fake_argv(), env=env).stdout.strip()
    try:
        info, = json.loads(cli("ls", *base, env=env).stdout)
        assert (info["id"], info["name"], info["backend"]) == (id, "unit", "headless")
        eventually(lambda: "ready ✓" in cli(*base, "screen", id, env=env).stdout)
        cli("type", *base, id, "one", env=env)
        cli(*base, "type", id, " two\nthree", "--paste", env=env)
        cli("keys", id, "enter", env=env)
        eventually(lambda: "⏺ reply one two|three" in cli("screen", id, env=env).stdout)
        cli("send", id, "again", env=env)

        def styled():
            s = json.loads(cli("screen", id, "--history", "--styled", env=env).stdout)
            return "⏺ reply again" in s["text"] and s

        assert len(eventually(styled)["styles"]) > 1
        invalid = cli(*base, "keys", id, "5", check=False, env=env)
        assert invalid.returncode != 0 and "bad_keys" in invalid.stderr
    finally:
        cli("close", id, *base, env=env)
    assert json.loads(cli("ls", env=env).stdout) == []
    assert cli("screen", id, env=env, check=False).returncode == 1
    assert json.loads((short_dir / STORE_FILE).read_text()) == {}


def test_cli_ptyd_foreground_options(short_dir):
    host = HeadlessBackend(short_dir)
    log = short_dir / "daemon.log"
    env = os.environ | {"TELETTY_MESSAGES": '{"terminal_exited":"Gone."}', "TELETTY_PORT": "unused-by-ptyd"}
    process = subprocess.Popen([str(Path(sys.executable).with_name("teletty")), "ptyd", str(host.path),
                                "--log", str(log), "--foreground", "--term-name", "Fixture", "--exit-note", "end={code}"],
                               stdin=subprocess.DEVNULL, env=env)
    try:
        eventually(host.path.exists)
        assert rpc(host.path, "ping")["pid"] == process.pid and log.is_file()
        query = ("import os, tty; tty.setraw(0); os.write(1, b'\\x1b[>q'); "
                 "print(os.read(0, 200).hex(), flush=True)")
        r = rpc(host.path, "open", argv=[sys.executable, "-c", query])
        id = r["id"]
        eventually(lambda: not rpc(host.path, "state", id=id)["alive"])
        screen = rpc(host.path, "screen", id=id)["text"]
        assert b"\x1bP>|Fixture\x1b\\".hex() in screen and "end=0" in screen
        rpc(host.path, "close", id=id)
        assert rpc(host.path, "state", id=id)["message"] == "Gone."
    finally:
        process.terminate()
        process.wait(timeout=5)
    assert not host.path.exists()


def test_cli_help_and_config_errors(short_dir):
    env = os.environ | {"TELETTY_DATA_DIR": str(short_dir), "TELETTY_PORT": "invalid"}
    r = cli("ls", env=env, check=False)
    assert r.returncode == 1 and "invalid_setting" in r.stderr
    assert "{serve,ptyd,open,ls,screen,keys,type,send,close}" in cli("--help", env=env).stdout
    assert "--foreground" in cli("ptyd", "--help", env=env).stdout
    assert "--token" in cli("serve", "--help", env=env).stdout
