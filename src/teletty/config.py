"""Installation defaults, environment configuration and overridable English text."""
from __future__ import annotations

import json
import os
import shlex
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from pathlib import Path

APP_NAME = "teletty"
HOST = "127.0.0.1"
PORT = 31650
BACKEND = "headless"
BACKENDS = ("headless", "tmux", "herdr")
COLS, ROWS = 160, 48
EXIT_NOTE = "[process exited with code {code}]"
DAEMON = (sys.executable, "-m", "teletty.ptyd")
SOCKET_FILE, DAEMON_LOG, STORE_FILE = "ptyd.sock", "ptyd.log", "terminals.json"
IDENTITY_OPTION = "@teletty_id"
TMUX = "tmux"
TMUX_CONFIG = os.devnull
TMUX_PLACEHOLDER = ("/bin/sleep", "60")
BUFFER_PREFIX = APP_NAME + "-"
SHIM_EXCLUSIONS: tuple[str, ...] = ()
BINARY_DIRS = ("/opt/homebrew/bin", "/usr/local/bin")
HERDR_SOCKET = Path("~/.config/herdr/herdr.sock")
HERDR_ENABLED, HERDR_TIMEOUT, READY_TIMEOUT = True, 2.0, 20.0
STATIC_DIR = Path(__file__).with_name("static")

ENGLISH = {
    "invalid_setting": "Invalid value for {setting}: {value}",
    "invalid_request": "Invalid request.",
    "bad_keys": "Choose between 1 and 32 public key names.",
    "bad_key": "Unsupported key: {key}",
    "bad_argv": "Supply a nonempty argument list with an executable.",
    "bad_env": "Environment names and values must be valid strings.",
    "bad_cwd": "Working directory does not exist: {path}",
    "bad_size": "Terminal dimensions must be positive and fit the PTY window size.",
    "bad_namespace": "The socket namespace must be a single directory name.",
    "unknown_backend": "Unknown backend: {backend}",
    "backend_unavailable": "This backend is unavailable.",
    "different_host": "This terminal is on another host ({socket}).",
    "terminal_not_found": "Terminal not found: {id}",
    "invalid_handle": "Invalid stored handle for terminal {id}.",
    "terminal_exited": "The terminal session has exited.",
    "typing_unsupported": "This terminal accepts messages and named keys only.",
    "stale_prompt": "The dialog has changed. Read the screen again.",
    "bad_option": "The selected option is out of range.",
    "tmux_missing": "The tmux executable was not found.",
    "tmux_launch_failed": "Could not start the tmux session: {error}",
    "tmux_failed": "tmux failed: {error}",
    "tmux_exec_failed": "tmux failed: {error}",
    "tmux_close_failed": "tmux failed: {error}",
    "tmux_invalid": "tmux did not return a window and pane ID.",
    "pty_unavailable": "Pseudo-terminals are unavailable on this system.",
    "daemon_stopped": "The headless daemon is not running.",
    "daemon_unreachable": "The headless daemon did not respond: {error}",
    "daemon_invalid": "Invalid response from the headless daemon.",
    "daemon_failed": "The headless daemon could not complete the operation.",
    "daemon_detail": "{error}",
    "daemon_start": "Could not start the headless daemon. See {path}.",
    "daemon_exec_failed": "Could not start the headless daemon. See {path}.",
    "launch_failed": "Could not start {executable}: {error}",
    "decode_failed": "[terminal output could not be decoded]",
    "unknown_operation": "Unknown operation: {op}",
    "store_read": "Could not read the terminal store at {path}: {error}",
    "store_write": "Could not write the terminal store at {path}: {error}",
    "store_invalid": "Invalid terminal store at {path}.",
    "herdr_invalid": "Invalid response from herdr.",
    "herdr_disconnected": "The herdr connection closed.",
    "herdr_overflow": "The herdr response is too large.",
    "herdr_disabled": "The herdr connection is disabled.",
    "herdr_unavailable": "Could not connect to herdr.",
    "herdr_failed": "herdr could not complete the operation ({host_code}).",
    "herdr_unknown_code": "herdr_failed",
    "agent_blocked": "The terminal is waiting for a dialog answer.",
    "agent_not_found": "The terminal session was not found.",
    "pane_not_found": "The terminal pane was not found.",
    "agent_not_ready": "The program in the terminal is not ready.",
    "timeout": "herdr timed out. Check the terminal state.",
    "herdr_attach": "herdr · {workspace} / {tab}",
    "unauthorized": "A valid bearer token is required.",
    "http_missing": "Install the http extra to run the server.",
    "web_note": "The web UI is not installed. Use the CLI or the HTTP API.",
    "cli_description": "Open and control persistent interactive terminals.",
    "cli_error": "{code}: {detail}",
    "serve_help": "Serve the HTTP API and web UI.",
    "ptyd_help": "Run the headless PTY daemon.",
    "open_help": "Open a terminal and print its ID.",
    "ls_help": "List stored terminals.",
    "screen_help": "Read the visible screen or its history.",
    "keys_help": "Send named keys.",
    "type_help": "Type text without Enter.",
    "send_help": "Submit text with Enter.",
    "close_help": "Close a terminal and remove its handle.",
}


class Messages:
    """A per-application catalog. Overrides use the placeholders in ENGLISH."""

    def __init__(self, overrides: Mapping[str, str] | None = None):
        self.overrides = dict(overrides or {})

    def __call__(self, label: str, **values) -> str:
        template = self.overrides[label] if label in self.overrides else ENGLISH[label]
        return template.format(**values)


DEFAULT_MESSAGES = Messages()


class TelettyError(Exception):
    """An application-facing error with a machine-readable code."""
    code = "teletty_error"

    def __init__(self, message: str, code: str | None = None):
        super().__init__(message)
        if code is not None:
            self.code = code

    @classmethod
    def from_code(cls, code: str, messages: Messages = DEFAULT_MESSAGES, **values):
        return cls(messages(code, **values), code)


def state_dir() -> Path:
    root = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state"
    return Path(root).expanduser() / APP_NAME


def _words(value: str) -> tuple[str, ...]:
    if not value.lstrip().startswith("["):
        return tuple(shlex.split(value))
    words = json.loads(value)
    if not isinstance(words, list) or not all(isinstance(word, str) for word in words):
        raise ValueError
    return tuple(words)


def parse_setting(name: str, value: str):
    """Parse either an environment value or the corresponding CLI option."""
    try:
        if name == "port":
            port = int(value)
            if not 0 <= port <= 65535:
                raise ValueError
            return port
        if name in ("cols", "rows"):
            size = int(value)
            if not 1 <= size <= 65535:
                raise ValueError
            return size
        if name in ("herdr_timeout", "herdr_ready_timeout"):
            timeout = float(value)
            if not 0 < timeout < float("inf"):
                raise ValueError
            return timeout
        if name == "herdr_enabled":
            return {"1": True, "true": True, "yes": True, "on": True,
                    "0": False, "false": False, "no": False, "off": False}[value.lower()]
        if name in ("data_dir", "tmux_config", "herdr_socket"):
            return Path(value).expanduser()
        if name in ("daemon", "daemon_args", "shim_exclusions"):
            words = _words(value)
            if name == "daemon" and not words:
                raise ValueError
            return words
        if name == "backend" and value not in BACKENDS:
            raise ValueError
        if name == "messages":
            labels = json.loads(value)
            if not isinstance(labels, dict) or not all(isinstance(v, str) for v in labels.values()):
                raise ValueError
            return Messages(labels)
        return value
    except (ValueError, KeyError) as exc:
        raise TelettyError.from_code("invalid_setting", setting=name, value=value) from exc


@dataclass
class Settings:
    data_dir: Path = field(default_factory=state_dir)
    host: str = HOST
    port: int = PORT
    token: str = ""
    backend: str = BACKEND
    app_name: str = APP_NAME
    cols: int = COLS
    rows: int = ROWS
    namespace: str = APP_NAME
    term_name: str = APP_NAME
    exit_note: str = EXIT_NOTE
    daemon: tuple[str, ...] = DAEMON
    daemon_args: tuple[str, ...] = ()
    tmux_executable: str = TMUX
    tmux_socket: str = APP_NAME
    tmux_config: Path = Path(TMUX_CONFIG)
    tmux_identity_option: str = IDENTITY_OPTION
    tmux_buffer_prefix: str = BUFFER_PREFIX
    shim_exclusions: tuple[str, ...] = SHIM_EXCLUSIONS
    herdr_socket: Path = HERDR_SOCKET
    herdr_enabled: bool = HERDR_ENABLED
    herdr_timeout: float = HERDR_TIMEOUT
    herdr_ready_timeout: float = READY_TIMEOUT
    messages: Messages = field(default_factory=Messages)

    @classmethod
    def from_env(cls, **overrides) -> Settings:
        values = {}
        for setting in fields(cls):
            name = setting.name
            if name in overrides:
                values[name] = overrides[name]
            elif (raw := os.environ.get("TELETTY_" + name.upper())) is not None:
                values[name] = parse_setting(name, raw)
        return cls(**values)
