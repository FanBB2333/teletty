"""A durable registry of terminals shared by local clients and the HTTP server."""
from __future__ import annotations

import fcntl
import json
import os
import tempfile
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol
from uuid import uuid4

from .backends import HeadlessBackend, HerdrBackend, TerminalBackend, TmuxBackend, binary
from .config import BACKEND, BACKENDS, DEFAULT_MESSAGES, STORE_FILE, TMUX, Messages, Settings, TelettyError
from .herdr import Herdr
from .terminal import Terminal


class Store(Protocol):
    def all(self) -> list[dict]: ...
    def get(self, id: str) -> dict | None: ...
    def put(self, record: dict) -> None: ...
    def delete(self, id: str) -> None: ...


class JsonStore:
    def __init__(self, path: str | Path, *, messages: Messages = DEFAULT_MESSAGES):
        self.path, self.messages = Path(path), messages

    def _read(self) -> dict:
        try:
            data = json.loads(self.path.read_bytes())
        except FileNotFoundError:
            return {}
        except ValueError as exc:
            raise TelettyError.from_code("store_invalid", self.messages, path=self.path) from exc
        except OSError as exc:
            raise TelettyError.from_code("store_read", self.messages, path=self.path, error=exc) from exc
        if not isinstance(data, dict) or any(not isinstance(v, dict) or v.get("id") != k for k, v in data.items()):
            raise TelettyError.from_code("store_invalid", self.messages, path=self.path)
        return data

    def all(self) -> list[dict]:
        return list(self._read().values())

    def get(self, id: str) -> dict | None:
        return self._read().get(id)

    def put(self, record: dict) -> None:
        self._update(record["id"], record)

    def delete(self, id: str) -> None:
        self._update(id, None)

    def _update(self, id: str, record: dict | None) -> None:
        try:
            directory = self.path.parent
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            # The lock must survive replacing the data inode. Every writer rereads under this lock.
            fd = os.open(str(self.path) + ".lock", os.O_RDWR | os.O_CREAT, 0o600)
            with os.fdopen(fd, "rb+") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                data = self._read()
                if record is None:
                    data.pop(id, None)
                else:
                    data[id] = record
                path = None
                try:
                    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory,
                                                     prefix=self.path.name + ".", delete=False) as tmp:
                        path = Path(tmp.name)
                        json.dump(data, tmp, ensure_ascii=False, separators=(",", ":"))
                        tmp.flush()
                        os.fsync(tmp.fileno())
                    os.replace(path, self.path)
                finally:
                    if path is not None:
                        path.unlink(missing_ok=True)
        except (OSError, TypeError, ValueError) as exc:
            raise TelettyError.from_code("store_write", self.messages, path=self.path, error=exc) from exc


class Fleet:
    def __init__(self, store: Store, backends: Mapping[str, TerminalBackend], *,
                 default_backend: str = BACKEND, messages: Messages = DEFAULT_MESSAGES):
        self.store, self.backends = store, dict(backends)
        self.default_backend, self.messages = default_backend, messages
        for record in self.store.all():
            self._restore_group(record)

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> Fleet:
        s = settings or Settings.from_env()
        messages = s.messages
        executable = binary(TMUX, s.tmux_executable if s.tmux_executable != TMUX else "", s.shim_exclusions)
        backends = {
            "headless": HeadlessBackend(s.data_dir, s.cols, s.rows, s.namespace, s.daemon, s.daemon_args,
                                        term_name=s.term_name, exit_note=s.exit_note, messages=messages),
            "tmux": TmuxBackend(executable, s.tmux_socket,
                                config=s.tmux_config, identity_option=s.tmux_identity_option,
                                buffer_prefix=s.tmux_buffer_prefix, messages=messages),
            "herdr": HerdrBackend(Herdr(s.herdr_socket, s.herdr_enabled, s.herdr_timeout, messages=messages),
                                  ready_timeout=s.herdr_ready_timeout),
        }
        return cls(JsonStore(Path(s.data_dir) / STORE_FILE, messages=messages), backends,
                   default_backend=s.backend, messages=messages)

    def _restore_group(self, record: dict) -> None:
        backend = self.backends.get(record.get("backend"))
        handle = record.get("handle")
        if (isinstance(backend, HerdrBackend) and self._same_host(record, backend)
                and isinstance(handle, dict) and handle.get("session") and handle.get("workspace")):
            backend.workspaces[handle["session"]] = handle["workspace"]

    @staticmethod
    def _host(name: str, backend: TerminalBackend) -> dict:
        return {"backend": name, "socket": getattr(backend, "host_socket", None)}

    def _same_host(self, record: dict, backend: TerminalBackend) -> bool:
        return record.get("host") is None or record["host"] == self._host(record["backend"], backend)

    def reconnect(self) -> dict:
        """Check the original handles independently. A host outage never triggers a new launch."""
        states = {}
        for record in self.store.all():
            self._restore_group(record)
            try:
                states[record["id"]] = self._terminal(record).state()
            except Exception as exc:
                states[record["id"]] = {"error": str(exc)}
        return states

    def shutdown(self) -> None:
        """Release ownership of the registry. Handles and terminal processes persist."""

    def _backend(self, name: str) -> TerminalBackend:
        try:
            return self.backends[name]
        except KeyError:
            raise TelettyError.from_code("unknown_backend", self.messages, backend=name) from None

    def available(self) -> dict:
        result = {}
        for name in dict.fromkeys((*BACKENDS, *self.backends)):
            backend = self.backends.get(name)
            if backend is None:
                result[name] = {"ok": False, "note": self.messages("backend_unavailable")}
            elif hasattr(backend, "availability"):
                result[name] = backend.availability()
            else:
                result[name] = {"ok": True, "note": ""}
        return result

    def _record(self, id: str) -> dict:
        record = self.store.get(id)
        if record is None:
            raise TelettyError.from_code("terminal_not_found", self.messages, id=id)
        return record

    def _terminal(self, record: dict) -> Terminal:
        if not isinstance(record.get("handle"), dict) or not isinstance(record.get("backend"), str):
            raise TelettyError.from_code("invalid_handle", self.messages, id=record["id"])
        backend = self._backend(record["backend"])
        if not self._same_host(record, backend):
            host = record["host"]
            if not isinstance(host, dict) or "socket" not in host:
                raise TelettyError.from_code("invalid_handle", self.messages, id=record["id"])
            raise TelettyError.from_code("different_host", self.messages, socket=host["socket"])
        return Terminal(backend, record["handle"], messages=self.messages)

    def _info(self, record: dict, *, opening=False) -> dict:
        info = {k: record[k] for k in ("id", "name", "backend", "cwd", "argv", "created")}
        try:
            terminal = self._terminal(record)
            backend = terminal.backend
            if hasattr(backend, "registry_status"):
                status = backend.registry_status(terminal.handle)
            else:
                status = "running" if terminal.alive() else "exited"
            return info | {"status": status, "typing": getattr(backend, "typing", callable(getattr(backend, "type", None))),
                           "attach": terminal.attach()}
        except Exception as exc:
            if opening:
                raise
            return info | {"status": "unavailable", "error": str(exc), "typing": False, "attach": None}

    def open(self, argv: Sequence[str], name: str | None = None, cwd: str | Path | None = None,
             env: Mapping[str, str] | None = None, backend: str | None = None) -> dict:
        if (not isinstance(argv, (list, tuple)) or not argv
                or any(not isinstance(a, str) or "\x00" in a for a in argv) or not argv[0]):
            raise TelettyError.from_code("bad_argv", self.messages)
        if env is not None and (not isinstance(env, Mapping) or any(
                not isinstance(k, str) or not k or "=" in k or "\x00" in k
                or not isinstance(v, str) or "\x00" in v for k, v in env.items())):
            raise TelettyError.from_code("bad_env", self.messages)
        directory = Path(cwd or Path.cwd()).expanduser().absolute()
        if not directory.is_dir():
            raise TelettyError.from_code("bad_cwd", self.messages, path=directory)
        backend_name = backend if backend is not None else self.default_backend
        transport = self._backend(backend_name)
        id = uuid4().hex
        name = name or Path(argv[0]).name
        spec = {"session": id, "name": name, "cwd": str(directory), "argv": list(argv), "env": dict(env or {})}
        host = self._host(backend_name, transport)
        handle = transport.open(spec)
        record = {"id": id, "name": name, "backend": backend_name, "cwd": str(directory), "argv": list(argv),
                  "created": datetime.now(timezone.utc).isoformat(), "handle": handle, "host": host}
        try:
            info = self._info(record, opening=True)
            self.store.put(record)
        except Exception:
            transport.close(handle)
            raise
        return info

    def get(self, id: str) -> dict:
        return self._info(self._record(id))

    def list(self) -> list[dict]:
        return [self._info(record) for record in self.store.all()]

    def terminal(self, id: str) -> Terminal:
        return self._terminal(self._record(id))

    def screens(self, ids: Iterable[str] | None = None) -> dict:
        result = {}
        records = {r["id"]: r for r in self.store.all()}
        for id in records if ids is None else ids:
            try:
                if id not in records:
                    raise TelettyError.from_code("terminal_not_found", self.messages, id=id)
                result[id] = self._terminal(records[id]).preview()
            except Exception as exc:
                # Plugin backends can raise their own exceptions. One pane must not break the wall.
                result[id] = {"error": str(exc)}
        return result

    def close(self, id: str) -> None:
        self.terminal(id).close()
        self.store.delete(id)
