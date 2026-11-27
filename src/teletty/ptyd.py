"""Headless PTY host. Each Unix socket connection carries one JSON request and reply."""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import pty
import selectors
import signal
import socket
import struct
import sys
import termios
import time
from uuid import uuid4

from .config import APP_NAME, COLS, ROWS, EXIT_NOTE, DEFAULT_MESSAGES, TelettyError, parse_setting
from .keys import pty_bytes
from .vt import Screen

PASTE_GAP = .1   # between a paste and its Enter, as a person would leave
KEY_GAP = .03    # between keys, so a CLI reads them one at a time
IDLE_EXIT = 600  # seconds without any terminal before the daemon leaves
MAX_REQUEST = 8 << 20


class Gone(TelettyError):
    code = "terminal_exited"


class Term:
    def __init__(self, spec: dict, term_name=APP_NAME, exit_note=EXIT_NOTE, messages=DEFAULT_MESSAGES):
        self.messages, self.exit_note = messages, exit_note
        self.id = uuid4().hex
        self.name = str(spec.get('name') or '')
        self.cols, self.rows = int(spec.get('cols') or COLS), int(spec.get('rows') or ROWS)
        if not 1 <= self.cols <= 65535 or not 1 <= self.rows <= 65535:
            raise TelettyError.from_code('bad_size', messages)
        self.out = bytearray()
        self.screen = Screen(self.cols, self.rows, reply=lambda s: self.out.extend(s.encode()), term_name=term_name)
        self.timed: list[tuple[float, bytes]] = []
        self.started = self.output_at = time.time()
        self.bytes, self.code, self.alive, self.reading = 0, None, True, True
        self.error: str | None = None
        argv, cwd = [str(a) for a in spec['argv']], str(spec.get('cwd') or os.path.expanduser('~'))
        if not argv or not argv[0]:
            raise TelettyError.from_code('bad_argv', messages)
        env = {str(k): str(v) for k, v in (spec.get('env') or os.environ).items()}
        size = struct.pack('HHHH', self.rows, self.cols, 0, 0)
        pid, fd = pty.fork()
        if pid == 0:  # the child: a fresh session whose controlling terminal is the pseudo-terminal
            try:
                for sig in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM, signal.SIGPIPE, signal.SIGCHLD, signal.SIGXFSZ):
                    signal.signal(sig, signal.SIG_DFL)
                fcntl.ioctl(0, termios.TIOCSWINSZ, size)
                os.closerange(3, 1 << 16)
                os.chdir(cwd)
                os.execvpe(argv[0], argv, env)
            except BaseException as e:  # noqa: BLE001 - the reason is shown on the terminal itself
                detail = messages('launch_failed', executable=argv[0], error=e)
                os.write(2, (detail + '\r\n').encode(errors='replace'))
            finally:
                os._exit(127)
        self.pid, self.fd = pid, fd
        os.set_blocking(fd, False)

    def state(self) -> dict:
        state = {'id': self.id, 'name': self.name, 'pid': self.pid, 'alive': self.alive and self.error is None,
                 'code': self.code, 'started': self.started, 'output_at': self.output_at, 'bytes': self.bytes,
                 'bracketed': 2004 in self.screen.modes, 'title': self.screen.title}
        if self.error is not None:
            state['error'] = self.error
        return state

    def read(self) -> bool:
        """Take what the CLI wrote. False once nothing will come any more."""
        try:
            data = os.read(self.fd, 65536)
        except BlockingIOError:
            return True
        except OSError:  # EIO: every process holding the other side has closed it
            return False
        if not data:
            return False
        self.got(data)
        return True

    def got(self, data: bytes) -> None:
        self.bytes += len(data)
        self.output_at = time.time()
        self.decode(data)

    def decode(self, data: bytes) -> None:
        if self.error is not None:
            return
        try:
            self.screen.feed(data)
        except Exception:
            # Drain the PTY without decoding further. The child still belongs to
            # this entry until it exits or the owner explicitly closes it.
            self.error = self.messages('decode_failed')
            self.out.clear()
            self.timed.clear()

    def text(self, history: bool, colours: bool) -> str:
        text = self.screen.text(history=history, colours=colours)
        if self.error is not None:
            return '\n'.join(filter(None, (text.rstrip('\n'), self.error)))
        return text

    def flush(self) -> None:
        now = time.monotonic()
        while self.timed and self.timed[0][0] <= now:
            self.out.extend(self.timed.pop(0)[1])
        while self.out and self.alive:
            try:
                n = os.write(self.fd, self.out)
            except BlockingIOError:
                return
            except OSError:
                self.out.clear()
                return
            del self.out[:n]

    def schedule(self, chunks: list[bytes], gap: float) -> None:
        start = max(time.monotonic(), self.timed[-1][0] + gap if self.timed else 0)
        self.timed.extend((start + i * gap, c) for i, c in enumerate(chunks))

    def paste(self, text: str, enter: bool) -> None:
        if not self.alive or self.error is not None:
            raise Gone.from_code('terminal_exited', self.messages)
        body = text.replace('\r\n', '\n')  # line feeds stay line feeds, as with `tmux paste-buffer -r`
        data = ('\x1b[200~' + body.replace('\x1b[201~', '') + '\x1b[201~') if 2004 in self.screen.modes else body
        self.schedule([data.encode()] + ([b'\r'] if enter else []), PASTE_GAP)

    def keys(self, keys: list[str]) -> None:
        if not self.alive or self.error is not None:
            raise Gone.from_code('terminal_exited', self.messages)
        app = 1 in self.screen.modes  # application cursor keys
        chunks = [pty_bytes(key, app, self.messages) for key in keys]
        self.schedule(chunks, KEY_GAP)

    def poll(self) -> None:
        if not self.alive:
            return
        try:
            pid, status = os.waitpid(self.pid, os.WNOHANG)
        except ChildProcessError:
            pid, status = self.pid, 0
        if pid:
            self.alive, self.code = False, os.waitstatus_to_exitcode(status) if status else 0
            for _ in range(64):  # what it wrote just before it ended; a process it left behind may still hold the terminal
                try:
                    data = os.read(self.fd, 65536) if self.reading else b''
                except OSError:
                    break
                if not data:
                    break
                self.got(data)
            note = self.exit_note.replace('{code}', str(self.code))
            self.decode(f'\r\n{note}\r\n'.encode())

    def signal(self, sig: int) -> None:
        if not self.alive:
            # A retained final screen can outlive its old PID. Verify the PTY still owns the group.
            try:
                if os.tcgetpgrp(self.fd) != self.pid:
                    return
            except OSError:
                return
        kill(self.pid, sig)


def kill(pgid: int, sig: int) -> None:
    try:
        os.killpg(pgid, sig)
    except (ProcessLookupError, PermissionError):
        pass


class Daemon:
    def __init__(self, path: str, term_name=APP_NAME, exit_note=EXIT_NOTE, messages=DEFAULT_MESSAGES):
        self.path = os.fspath(path)
        self.term_name, self.exit_note, self.messages = term_name, exit_note, messages
        self.terms: dict[str, Term] = {}
        self.sel = selectors.DefaultSelector()
        self.kills: list[tuple[float, int]] = []  # closed terminals' process groups, killed if still there by then
        self.stop = False
        self.idle = time.monotonic()

    def serve(self) -> int:
        lock = open(self.path + '.lock', 'w')
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock.close()
            return 0  # another daemon already serves this socket
        try:
            os.unlink(self.path)
        except FileNotFoundError:
            pass
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(self.path)
        os.chmod(self.path, 0o600)
        server.listen(16)
        server.setblocking(False)
        self.sel.register(server, selectors.EVENT_READ, None)
        signal.signal(signal.SIGTERM, lambda *_: setattr(self, 'stop', True))
        for sig in (signal.SIGHUP, signal.SIGINT):
            signal.signal(sig, signal.SIG_IGN)
        try:
            while not self.stop:
                busy = any(t.out or t.timed for t in self.terms.values())
                for key, _ in self.sel.select(.02 if busy else .5):
                    if key.data is None:
                        self.accept(server)
                    elif key.data.reading and not key.data.read():
                        key.data.reading = False
                        self.sel.unregister(key.fileobj)
                for t in list(self.terms.values()):
                    t.flush()
                    t.poll()
                    if not t.alive and t.reading:
                        t.reading = False
                        self.sel.unregister(t.fd)
                now = time.monotonic()
                for at, pid in list(self.kills):
                    try:
                        done = os.waitpid(pid, os.WNOHANG)[0]
                    except ChildProcessError:
                        done = pid
                    if done:
                        self.kills.remove((at, pid))
                    elif at <= now:
                        kill(pid, signal.SIGKILL)
                if self.terms:
                    self.idle = now
                elif now - self.idle > IDLE_EXIT and not self.kills:
                    break
        finally:
            for t in self.terms.values():
                t.signal(signal.SIGHUP)
            try:
                os.unlink(self.path)
            except FileNotFoundError:
                pass
            server.close()
            self.sel.close()
            lock.close()
        return 0

    def accept(self, server: socket.socket) -> None:
        try:
            conn, _ = server.accept()
        except BlockingIOError:
            return
        with conn:
            conn.settimeout(3)
            data = b''
            try:
                while not data.endswith(b'\n') and len(data) < MAX_REQUEST:
                    chunk = conn.recv(65536)
                    if not chunk:
                        break
                    data += chunk
                try:
                    answer = {'ok': True} | self.handle(json.loads(data))
                except Gone as e:
                    answer = {'ok': False, 'gone': True, 'message': str(e)}
                except TelettyError as e:
                    answer = {'ok': False, 'message': str(e)}
                except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
                    answer = {'ok': False, 'message': self.messages('invalid_request')}
                except OSError as e:
                    answer = {'ok': False, 'message': self.messages('daemon_detail', error=e)}
                except Exception:
                    answer = {'ok': False, 'message': self.messages('daemon_failed')}
                conn.sendall(json.dumps(answer, ensure_ascii=False).encode() + b'\n')
            except OSError:
                pass

    def term(self, req: dict) -> Term:
        t = self.terms.get(str(req.get('id')))
        if not t:
            raise Gone.from_code('terminal_exited', self.messages)
        return t

    def handle(self, req: dict) -> dict:
        op = req.get('op')
        if op == 'ping':
            return {'pid': os.getpid(), 'terms': len(self.terms)}
        if op == 'open':
            t = Term(req, self.term_name, self.exit_note, self.messages)
            self.terms[t.id] = t
            self.sel.register(t.fd, selectors.EVENT_READ, t)
            return t.state()
        if op == 'list':
            return {'terms': [t.state() for t in self.terms.values()]}
        t = self.term(req)
        if op == 'state':
            return t.state()
        if op == 'screen':
            return t.state() | {'text': t.text(history=bool(req.get('history')), colours=bool(req.get('colours')))}
        if op == 'paste':
            t.paste(str(req.get('text') or ''), bool(req.get('enter')))
            return {}
        if op == 'keys':
            t.keys([str(k) for k in req.get('keys') or []])
            return {}
        if op == 'close':
            # Like closing a terminal window: the CLI's process group hears a hangup, and anything left a moment later is killed.
            t.signal(signal.SIGHUP)
            if t.alive:
                self.kills.append((time.monotonic() + 3, t.pid))
            if t.reading:
                t.reading = False
                self.sel.unregister(t.fd)
            os.close(t.fd)
            t.alive = False
            del self.terms[t.id]
            return {}
        raise TelettyError.from_code('unknown_operation', self.messages, op=op)


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("socket")
    parser.add_argument("--log")
    parser.add_argument("--foreground", action="store_true")
    parser.add_argument("--term-name")
    parser.add_argument("--exit-note")


def run(args) -> int:
    path = os.path.abspath(args.socket)
    log = os.path.abspath(args.log) if args.log else os.devnull
    term_name = os.environ.get("TELETTY_TERM_NAME", APP_NAME) if args.term_name is None else args.term_name
    exit_note = os.environ.get("TELETTY_EXIT_NOTE", EXIT_NOTE) if args.exit_note is None else args.exit_note
    messages = getattr(args, "messages", None)
    if messages is None:
        raw = os.environ.get("TELETTY_MESSAGES")
        messages = DEFAULT_MESSAGES if raw is None else parse_setting("messages", raw)
    if not args.foreground:
        if os.fork():
            return 0
        os.setsid()
    os.umask(0o077)
    os.chdir("/")
    out = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    devnull = os.open(os.devnull, os.O_RDONLY)
    os.dup2(devnull, 0)
    os.dup2(out, 1)
    os.dup2(out, 2)
    os.close(out)
    os.close(devnull)
    return Daemon(path, term_name, exit_note, messages).serve()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog=f"python -m {__package__}.ptyd")
    add_arguments(parser)
    parser.add_argument("--messages", type=lambda raw: parse_setting("messages", raw), default=None)
    return run(parser.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
