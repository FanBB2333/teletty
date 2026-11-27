"""Terminal transports and persistent handles for independent terminal hosts."""
from __future__ import annotations

import hashlib
import json
import os
import shlex
import socket
import subprocess
import sys
import tempfile
import threading
import time
from abc import ABC, abstractmethod
from pathlib import Path
from uuid import uuid4

from .config import (
    APP_NAME, BINARY_DIRS, BUFFER_PREFIX, COLS, DAEMON, DAEMON_LOG, DEFAULT_MESSAGES,
    IDENTITY_OPTION, READY_TIMEOUT, ROWS, SHIM_EXCLUSIONS, SOCKET_FILE, TMUX_CONFIG,
    TMUX_PLACEHOLDER, Messages, TelettyError,
)
from .herdr import Herdr, HerdrError
from .keys import TMUX_KEYS

HISTORY = 1500
FOREIGN = ("TMUX", "TERM_PROGRAM", "TERM_SESSION_ID", "ITERM_", "KITTY_", "WEZTERM_", "ALACRITTY_",
           "GHOSTTY_", "VTE_VERSION", "CMUX_", "HERDR_", "WINDOWID", "COLUMNS", "LINES")


class BackendError(TelettyError):
    code = "backend_error"


class Stopped(BackendError):
    """The daemon is not running, or no longer holds the terminal."""
    code = "daemon_stopped"


def binary(name: str, explicit: str = "", exclude=SHIM_EXCLUSIONS) -> str | None:
    """Resolve an executable. Exclusions match both the original and resolved paths."""
    explicit = os.fspath(explicit) if explicit else ""

    def usable(path: Path) -> bool:
        if not path.is_file() or not os.access(path, os.X_OK):
            return False
        paths = (path, path.resolve())
        if callable(exclude):
            return not any(exclude(p) for p in paths)
        return not any(part.lower() in str(p).lower() for p in paths for part in (exclude or ()))

    if explicit and "/" in explicit:
        candidates = [Path(explicit).expanduser()]
    else:
        candidates = [Path(d) / (explicit or name) for d in os.get_exec_path()]
        if not explicit:
            candidates.extend(Path(d) / name for d in BINARY_DIRS)
    return next((str(p.absolute()) for p in candidates if usable(p)), None)


class TerminalBackend(ABC):
    messages = DEFAULT_MESSAGES
    host_socket: str | None = None

    def registry_status(self, handle: dict) -> str:
        return "running" if self.alive(handle) else "exited"

    @property
    def typing(self) -> bool:
        return type(self).type is not TerminalBackend.type

    @abstractmethod
    def open(self, spec: dict) -> dict: ...

    @abstractmethod
    def alive(self, handle: dict) -> bool: ...

    @abstractmethod
    def screen(self, handle: dict, colours: bool = False) -> str:
        """Read with scrollback, optionally retaining ANSI colours."""

    @abstractmethod
    def glance(self, handle: dict) -> str: ...

    def preview(self, handle: dict) -> str:
        return self.glance(handle)

    @abstractmethod
    def submit(self, handle: dict, text: str) -> None: ...

    @abstractmethod
    def keys(self, handle: dict, keys: list[str]) -> None: ...

    def type(self, handle: dict, text: str, paste: bool = False) -> None:
        raise BackendError.from_code("typing_unsupported", self.messages)

    @abstractmethod
    def state(self, handle: dict) -> dict: ...

    @abstractmethod
    def close(self, handle: dict) -> None: ...

    def attach(self, handle: dict) -> str | None:
        return None

    def availability(self) -> dict:
        return {"ok": True, "note": ""}


class TmuxBackend(TerminalBackend):
    def __init__(self, executable: str | None, socket: str, runner=None, identity_option=IDENTITY_OPTION,
                 config=None, *, buffer_prefix=BUFFER_PREFIX, messages: Messages = DEFAULT_MESSAGES, attach_executable=None):
        self.executable, self.socket, self.runner = executable, socket, runner
        self.identity_option, self.config = identity_option, os.fspath(config or TMUX_CONFIG)
        self.buffer_prefix, self.messages = buffer_prefix, messages
        self.attach_executable = attach_executable

    @property
    def host_socket(self):
        directory = Path(os.environ.get("TMUX_TMPDIR") or "/tmp") / f"tmux-{os.getuid()}"
        return str((directory / self.socket).resolve())

    def availability(self):
        return {"ok": bool(self.executable), "note": "" if self.executable else self.messages("tmux_missing")}

    def call(self, *args: str, input: str | None = None, check=True):
        if not self.executable:
            raise BackendError.from_code("tmux_missing", self.messages)
        # tmux parses a trailing semicolon as a command separator even in an argv array.
        arguments = [arg[:-1] + r"\;" if arg.endswith(";") else arg for arg in map(os.fspath, args)]
        try:
            r = self.runner(*arguments, input=input) if self.runner else subprocess.run(
                [self.executable, "-L", self.socket, "-f", self.config, *arguments],
                input=input, capture_output=True, text=True, timeout=10)
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            label = "tmux_exec_failed" if "tmux_exec_failed" in self.messages.overrides else "tmux_failed"
            raise BackendError(self.messages(label, error=exc), "tmux_failed") from exc
        if check and r.returncode:
            raise BackendError.from_code("tmux_failed", self.messages, error=r.stderr.strip())
        return r

    def has_session(self, name):
        return self.call("has-session", "-t", "=" + name, check=False).returncode == 0

    @staticmethod
    def _env_args(env):
        return [arg for k, v in env.items() for arg in ("-e", f"{k}={v}")]

    def launch_session(self, name, command, *, cwd, env):
        """Launch a detached named session using the caller's shell command."""
        result = self.call("new-session", "-d", "-s", name, "-x", str(COLS), "-y", str(ROWS),
                           "-c", cwd, *self._env_args(env), "--", command, check=False)
        if result.returncode:
            raise BackendError.from_code("tmux_launch_failed", self.messages, error=result.stderr.strip())

    def capture_session(self, name):
        # The colon selects the active pane of this exact session, even when
        # another window in the tmux server happens to have the same name.
        return self.call("capture-pane", "-p", "-t", "=" + name + ":").stdout

    def session_text(self, name, text):
        self.call("send-keys", "-t", "=" + name + ":", "-l", "--", text)

    def session_keys(self, name, keys):
        self.call("send-keys", "-t", "=" + name + ":", "--", *[TMUX_KEYS.get(k, k) for k in keys])

    def kill_session(self, name):
        r = self.call("kill-session", "-t", "=" + name, check=False)
        if r.returncode and self.has_session(name):
            raise BackendError.from_code("tmux_failed", self.messages, error=r.stderr.strip())

    def open(self, spec):
        session = spec["session"]
        args = ["new-window", "-t", "=" + session + ":"] if self.has_session(session) else [
            "new-session", "-s", session, "-x", str(COLS), "-y", str(ROWS)]
        args += ["-d", "-n", spec["name"], "-P", "-F", "#{window_id} #{pane_id}", "-c", spec["cwd"]]
        env = self._env_args(spec["env"])
        # Enable remain-on-exit before exec so even a failed launch stays readable.
        result = self.call(*args, *env, *TMUX_PLACEHOLDER)
        try:
            window, pane = result.stdout.strip().split()
        except ValueError as exc:
            raise BackendError.from_code("tmux_invalid", self.messages, error=exc) from exc
        handle = {"session": session, "window": window, "pane": pane, "identity": uuid4().hex}
        try:
            self.call("set-option", "-p", "-t", pane, self.identity_option, handle["identity"])
            self.call("set-window-option", "-t", window, "remain-on-exit", "on")
            argv = spec["argv"]
            # tmux passes a single argument to a shell; preserve it as one literal executable.
            if len(argv) == 1:
                argv = [shlex.quote(argv[0])]
            self.call("respawn-pane", "-k", "-t", pane, "-c", spec["cwd"], *env, "--", *argv)
        except Exception:
            self.call("kill-pane", "-t", pane, check=False)
            raise
        return handle

    def identity(self, handle, *, check_host=False):
        fmt = "#{pane_dead} #{window_id} #{session_name} #{" + self.identity_option + "}"
        r = self.call("display-message", "-p", "-t", handle["pane"], fmt, check=False)
        if r.returncode and check_host:
            self.call("list-sessions", "-F", "#{session_id}")
        values = r.stdout.strip().split(maxsplit=2)
        if len(values) == 3 and r.returncode == 0:
            session, _, identity = values[2].rpartition(" ")
            if (values[1], session, identity) == (handle["window"], handle["session"], handle["identity"]):
                return values[0]
        return None

    def alive(self, handle):
        return self.identity(handle) == "0"

    def registry_status(self, handle):
        return "running" if self.identity(handle, check_host=True) == "0" else "exited"

    def _capture(self, handle, history, colours):
        if self.identity(handle) is None:
            raise BackendError.from_code("terminal_exited", self.messages)
        flags = (["-e"] if colours else []) + (["-S", f"-{HISTORY}"] if history else [])
        return self.call("capture-pane", "-p", "-J", *flags, "-t", handle["pane"]).stdout

    def screen(self, handle, colours=False):
        return self._capture(handle, True, colours)

    def glance(self, handle):
        return self._capture(handle, False, False)

    def preview(self, handle):
        return self._capture(handle, False, True)

    def _require_live(self, handle):
        if not self.alive(handle):
            raise BackendError.from_code("terminal_exited", self.messages)

    def _paste(self, handle, text, enter):
        name = self.buffer_prefix + uuid4().hex
        self.call("load-buffer", "-b", name, "-", input=text)
        try:
            self.call("paste-buffer", "-p", "-r", "-d", "-b", name, "-t", handle["pane"])
            if enter:
                self.call("send-keys", "-t", handle["pane"], "Enter")
        finally:
            self.call("delete-buffer", "-b", name, check=False)

    def submit(self, handle, text):
        self._require_live(handle)
        self._paste(handle, text, True)

    def keys(self, handle, keys):
        self._require_live(handle)
        self.call("send-keys", "-t", handle["pane"], "--", *[TMUX_KEYS.get(k, k) for k in keys])

    def type(self, handle, text, paste=False):
        self._require_live(handle)
        if paste:
            self._paste(handle, text, False)
        else:
            self.call("send-keys", "-t", handle["pane"], "-l", "--", text)

    def state(self, handle):
        return {"status": None if self.alive(handle) else "exited", "seq": None, "since": None}

    def close(self, handle):
        if self.identity(handle) is None:
            return
        r = self.call("kill-pane", "-t", handle["pane"], check=False)
        if r.returncode and self.identity(handle) is not None:
            label = "tmux_close_failed" if "tmux_close_failed" in self.messages.overrides else "tmux_failed"
            raise BackendError(self.messages(label, error=r.stderr.strip()), "tmux_failed")

    def attach(self, handle):
        return self.attach_session(handle["session"], handle["window"])

    def attach_session(self, name, window=None):
        executable = self.attach_executable or self.executable
        if not executable:
            return None
        target = "=" + name + (":" + window if window else "")
        return shlex.join([os.fspath(executable), "-L", self.socket, "attach", "-t", target])


class HerdrBackend(TerminalBackend):
    typing = False

    @property
    def host_socket(self):
        return str(self.client.path.resolve())

    def __init__(self, client: Herdr, ready_timeout=READY_TIMEOUT, *, messages=None):
        self.client, self.ready_timeout = client, ready_timeout
        self.messages = getattr(client, "messages", DEFAULT_MESSAGES) if messages is None else messages
        self.workspaces: dict[str, str] = {}
        self._workspace_lock = threading.Lock()

    def availability(self):
        try:
            self.client.agents()
        except HerdrError as exc:
            return {"ok": False, "note": str(exc)}
        return {"ok": True, "note": ""}

    def _id(self, result, field, key):
        item = result.get(field)
        if not isinstance(item, dict) or not isinstance(item.get(key), str):
            raise HerdrError.from_code("herdr_invalid", self.messages)
        return item[key]

    def _tab(self, spec):
        session = spec["session"]
        common = {"cwd": spec["cwd"], "env": spec["env"], "focus": False}
        with self._workspace_lock:
            workspace = self.workspaces.get(session)
            if workspace:
                try:
                    result = self.client.call("tab.create", common | {"workspace_id": workspace, "label": spec["name"]})
                    return workspace, result, False
                except HerdrError as exc:
                    if exc.code != "workspace_not_found":
                        raise
                    self.workspaces.pop(session, None)
            result = self.client.call("workspace.create", common | {"label": spec.get("workspace", spec["name"])})
            workspace = self._id(result, "workspace", "workspace_id")
            self.workspaces[session] = workspace
            return workspace, result, True

    def open(self, spec):
        workspace, r, first = self._tab(spec)
        handle = {"workspace": workspace, "tab": self._id(r, "tab", "tab_id")}
        try:
            handle["pane"] = self._id(r, "root_pane", "pane_id")
            handle["session"] = spec["session"]
            if first:
                self.client.call("tab.rename", {"tab_id": handle["tab"], "label": spec["name"]})
            end = time.monotonic() + self.ready_timeout
            while True:
                try:
                    started = self.client.call("agent.start", {
                        "name": spec["name"], "kind": spec.get("kind", Path(spec["argv"][0]).name),
                        "pane_id": handle["pane"], "args": spec["argv"][1:], "timeout_ms": 4000}, timeout=6)
                    handle["terminal"] = self._id(started, "agent", "terminal_id")
                    break
                except HerdrError as exc:
                    # A new shell may still be loading. Only retry an explicitly rejected start.
                    if exc.code in ("agent_pane_busy", "agent_pane_unavailable") and time.monotonic() < end:
                        time.sleep(.3)
                        continue
                    if exc.code not in ("timeout", "agent_not_ready", "agent_blocked"):
                        raise
                    break
            while not handle.get("terminal") and time.monotonic() < end:
                try:
                    handle["terminal"] = self.client.get(handle["pane"])["terminal_id"]
                except HerdrError as exc:
                    if exc.code != "agent_not_found":
                        raise
                    time.sleep(.1)
        except Exception:
            self.close(handle)
            raise
        return handle

    def _agent(self, handle):
        try:
            agent = self.client.get(handle["pane"])
        except HerdrError as exc:
            if exc.code in ("agent_not_found", "pane_not_found"):
                return None
            raise
        if handle.get("terminal") and handle["terminal"] != agent["terminal_id"]:
            return None
        return agent

    def state(self, handle):
        agent = self._agent(handle)
        if agent is None:
            return {"status": "exited", "seq": None, "since": None}
        return {"status": agent["agent_status"], "seq": agent.get("completion_seq") or 0, "since": None,
                "session": agent.get("agent_session"), "ready": agent.get("interactive_ready"),
                "terminal": agent["terminal_id"]}

    def alive(self, handle):
        return self.state(handle)["status"] != "exited"

    def _verify(self, handle):
        if handle.get("terminal") and self._agent(handle) is None:
            raise BackendError.from_code("terminal_exited", self.messages)

    def screen(self, handle, colours=False):
        return self.client.read(handle["pane"], colours=colours, verify=lambda: self._verify(handle))

    def glance(self, handle):
        self._verify(handle)
        read = self.client.call("agent.read", {"target": handle["pane"], "source": "visible"}).get("read")
        if not isinstance(read, dict) or not isinstance(read.get("text"), str):
            raise HerdrError.from_code("herdr_invalid", self.messages)
        return read["text"]

    def submit(self, handle, text):
        if not self.alive(handle):
            raise BackendError.from_code("terminal_exited", self.messages)
        self.client.prompt(handle["pane"], text)

    def keys(self, handle, keys):
        if not self.alive(handle):
            raise BackendError.from_code("terminal_exited", self.messages)
        self.client.keys(handle["pane"], keys)

    def close(self, handle):
        if handle.get("terminal") and self._agent(handle) is None:
            return
        try:
            self.client.call("tab.close", {"tab_id": handle["tab"]})
        except HerdrError as exc:
            if exc.code != "tab_not_found":
                raise

    def type(self, handle, text, paste=False):
        self._verify(handle)
        super().type(handle, text, paste)

    def attach(self, handle):
        return self.messages("herdr_attach", **handle)


def ptyd_socket(data_dir: Path, namespace=APP_NAME, *, messages=DEFAULT_MESSAGES) -> Path:
    path = Path(data_dir).absolute() / SOCKET_FILE
    capacity = 108 if sys.platform.startswith("linux") else 104
    if len(str(path)) < 100 and len(os.fsencode(path)) < capacity:
        return path
    if not namespace or namespace in (".", "..") or Path(namespace).name != namespace:
        raise BackendError.from_code("bad_namespace", messages)
    short = Path(tempfile.gettempdir()) / f"{namespace}-{os.getuid()}"
    short.mkdir(mode=0o700, exist_ok=True)
    return short / (hashlib.sha256(str(path).encode("utf-8", "surrogateescape")).hexdigest()[:16] + ".sock")


class HeadlessBackend(TerminalBackend):
    """A stateless client. Only open() may start a missing daemon."""

    @property
    def host_socket(self):
        return str(self.path.resolve())

    def __init__(self, data_dir: Path, cols=COLS, rows=ROWS, namespace=APP_NAME, daemon=DAEMON,
                 daemon_args=(), *, term_name=None, exit_note=None, messages: Messages = DEFAULT_MESSAGES):
        self.data_dir, self.cols, self.rows = Path(data_dir).absolute(), cols, rows
        self.path = ptyd_socket(self.data_dir, namespace, messages=messages)
        self.daemon, self.daemon_args = tuple(daemon), tuple(daemon_args)
        self.term_name, self.exit_note, self.messages = term_name, exit_note, messages
        self._spawn = threading.Lock()

    def availability(self):
        ok = hasattr(os, "forkpty")
        return {"ok": ok, "note": "" if ok else self.messages("pty_unavailable")}

    def _call(self, op, timeout=5, **kw):
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as stream:
                stream.settimeout(timeout)
                stream.connect(str(self.path))
                stream.sendall(json.dumps({"op": op, **kw}).encode() + b"\n")
                data = bytearray()
                while not data.endswith(b"\n"):
                    chunk = stream.recv(1 << 16)
                    if not chunk:
                        break
                    data.extend(chunk)
        except (FileNotFoundError, ConnectionRefusedError) as exc:
            raise Stopped.from_code("daemon_stopped", self.messages) from exc
        except OSError as exc:
            raise BackendError.from_code("daemon_unreachable", self.messages, error=exc) from exc
        try:
            reply = json.loads(data)
            if not isinstance(reply, dict) or not isinstance(reply.get("ok"), bool):
                raise ValueError
        except ValueError as exc:
            raise BackendError.from_code("daemon_invalid", self.messages) from exc
        if not reply["ok"]:
            if reply.get("gone"):
                raise Stopped.from_code("terminal_exited", self.messages)
            if detail := reply.get("message"):
                raise BackendError(self.messages("daemon_detail", error=detail), "daemon_failed")
            raise BackendError.from_code("daemon_failed", self.messages)
        return reply

    def ensure(self):
        with self._spawn:
            try:
                return self._call("ping")
            except Stopped:
                pass
            log = self.data_dir / DAEMON_LOG
            env = os.environ.copy()
            if self.term_name is not None:
                env["TELETTY_TERM_NAME"] = self.term_name
            if self.exit_note is not None:
                env["TELETTY_EXIT_NOTE"] = self.exit_note
            if self.messages.overrides:
                env["TELETTY_MESSAGES"] = json.dumps(self.messages.overrides)
            try:
                self.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
                subprocess.run([*self.daemon, str(self.path), "--log", str(log), *self.daemon_args], cwd="/",
                               start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=10, check=False, env=env)
            except (OSError, subprocess.TimeoutExpired) as exc:
                label = "daemon_exec_failed" if "daemon_exec_failed" in self.messages.overrides else "daemon_start"
                raise BackendError(self.messages(label, path=log, error=exc), "daemon_start") from exc
            end = time.monotonic() + 5
            while True:
                try:
                    return self._call("ping")
                except Stopped:
                    if time.monotonic() > end:
                        raise BackendError.from_code("daemon_start", self.messages, path=log) from None
                    time.sleep(.05)

    def open(self, spec):
        self.ensure()
        env = {k: v for k, v in os.environ.items() if not k.startswith(FOREIGN)}
        env |= {"TERM": "xterm-256color", "COLORTERM": "truecolor"} | spec["env"]
        r = self._call("open", argv=spec["argv"], cwd=spec["cwd"], env=env, name=spec["name"], cols=self.cols, rows=self.rows)
        return {"id": r["id"], "pid": r["pid"], "session": spec["session"], "name": spec["name"]}

    def _state(self, handle, *, check_host):
        try:
            reply = self._call("state", id=handle["id"])
        except Stopped as exc:
            if check_host and exc.code == "daemon_stopped":
                raise
            reply = {"alive": False}
        if "error" in reply:
            return {"status": "failed", "seq": None, "since": None, "error": reply["error"]}
        return {"status": None if reply["alive"] else "exited", "seq": None, "since": None}

    def state(self, handle):
        return self._state(handle, check_host=False)

    def registry_status(self, handle):
        return self._state(handle, check_host=True)["status"] or "running"

    def alive(self, handle):
        return self.state(handle)["status"] is None

    def _operation(self, handle, op, **params):
        try:
            return self._call(op, id=handle["id"], **params)
        except Stopped as exc:
            raise BackendError.from_code("terminal_exited", self.messages) from exc

    def screen(self, handle, colours=False):
        return self._operation(handle, "screen", history=True, colours=colours)["text"]

    def glance(self, handle):
        return self._operation(handle, "screen", history=False, colours=False)["text"]

    def preview(self, handle):
        return self._operation(handle, "screen", history=False, colours=True)["text"]

    def submit(self, handle, text):
        self._operation(handle, "paste", text=text, enter=True)

    def keys(self, handle, keys):
        self._operation(handle, "keys", keys=keys)

    def type(self, handle, text, paste=False):
        if not paste and len(text) <= 64 and all(c.isprintable() for c in text):
            self.keys(handle, list(text))
        else:
            self._operation(handle, "paste", text=text, enter=False)

    def close(self, handle):
        try:
            self._call("close", id=handle["id"])
        except Stopped:
            pass
