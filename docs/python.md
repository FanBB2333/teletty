# Python, CLI and HTTP reference

teletty requires Python 3.11 or later and Unix PTYs. The Python core and local CLI use the standard library. The HTTP module requires the `http` extra.

The high-level API and transports are exported at package level. Import the HTTP integration separately.

```python
from teletty import Fleet, JsonStore, Settings, Terminal
from teletty.backends import HeadlessBackend, HerdrBackend, TerminalBackend, TmuxBackend
from teletty.herdr import Feed, Herdr, HerdrError
from teletty.http import packed, router
```

## Fleet and storage

`Fleet.from_settings()` builds a local registry using `Settings.from_env()`. Pass a `Settings` instance for explicit configuration. To supply your own storage or transports, construct `Fleet(store, backends, *, default_backend="headless", messages=...)`. The backend mapping is keyed by transport name.

| Method | Result |
| --- | --- |
| `open(argv, name=None, cwd=None, env=None, backend=None)` | Open a new terminal and return its Info. Supply an argument list, including the executable. The name defaults to the executable basename and the working directory defaults to the caller's current directory. The effective default backend is headless. |
| `get(id)` | Return current Info. An unknown ID raises `TelettyError` with code `terminal_not_found`. |
| `list()` | Return a list of Info objects, including retained exited terminals. |
| `terminal(id)` | Bind a `Terminal` to the stored transport and original handle. |
| `screens(ids=None)` | Read one visible styled screen per selected ID. Defaults to all stored IDs. Each value is a screen or `{"error": "message"}`. |
| `available()` | Return backend names mapped to `{"ok": bool, "note": str}`. This probes the configured herdr client, checks for tmux and checks for PTY support. |
| `close(id)` | Close the identified terminal, then delete its record. A failed host close leaves the record available for retry. |
| `reconnect()` | Probe each stored handle and return a mapping of ID to backend state or an individual error. Server startup calls this method. Fleet construction restores herdr grouping, and each terminal operation connects to its original host. |
| `shutdown()` | End a fleet's lifecycle. Both the registry and its terminals persist. |

**Info** contains the public fields below. The fleet assigns a unique ID and uses it as the new terminal's backend session name.

```json
{
  "id": "example", "name": "shell", "backend": "headless", "cwd": "/tmp",
  "argv": ["/bin/sh"], "created": "2026-01-01T00:00:00+00:00",
  "status": "running", "typing": true, "attach": null
}
```

`created` is a UTC ISO 8601 timestamp. `status` is `running`, `exited`, `failed` after a decoder failure, or `unavailable` when the fleet cannot reach the stored host. An unavailable entry includes its own `error`, sets `typing` to false and has no attach command. For available entries, `typing` describes direct input support and `attach` gives the tmux command, herdr workspace/tab description, or `None` for headless.

A `Store` implements four synchronous methods.

```python
def all(self) -> list[dict]: ...
def get(self, id: str) -> dict | None: ...
def put(self, record: dict) -> None: ...
def delete(self, id: str) -> None: ...
```

Records contain `id`, `name`, `backend`, `cwd`, `argv`, `created`, the opaque `handle`, and a `host` object with the backend name and socket. A host mismatch leaves the record available for reconnection under the original settings. Older records use the configured host. Custom stores should preserve the handle and host as supplied. The launch environment is used only at launch.

`JsonStore(path)` stores a JSON object keyed by ID. The default path is `<data_dir>/terminals.json`. A writer locks a separate `.lock` file, rereads the latest registry, flushes and syncs a private temporary file in the same directory, and replaces the registry atomically. Independent CLI and server processes see each other's completed writes. An unreadable or malformed registry raises an error. Opening a terminal and updating the file span two systems. A reported write failure closes the newly opened terminal, though abruptly killing the opener between host creation and persistence can leave an unregistered terminal.

## A single terminal

Construct `Terminal(backend, handle, *, messages=...)` with a handle you already hold, or use `fleet.terminal(id)`.

| Method | Result or effect |
| --- | --- |
| `screen(history=False, styled=False)` | Read the visible screen. Enable history to include scrollback. A plain result has only `text`. |
| `preview()` | Read a visible styled screen. Equivalent to `screen(styled=True)`. |
| `prompt()` | Parse the current visible screen into a dialog, or return `None`. |
| `answer(digest, option, *, live=None)` | Reread the visible dialog, check the digest, then send the zero-based choice as keys. Pass a known liveness value when the host already checked the handle. |
| `keys(names)` | Send a list of 1–32 public key names. |
| `type(text, paste=False)` | Type literal text. Set `paste=True` for one paste. Both leave Enter to the caller. |
| `submit(text)` | Submit a message. Headless and tmux paste the text and send Enter. Herdr uses its prompt operation. |
| `state()` | Return the backend state described below. |
| `alive()` | Return whether the original terminal is still running. |
| `attach()` | Return the backend attach description. |
| `close()` | Close this backend handle. Use `fleet.close(id)` to remove its registry entry as well. |

A successful input call acknowledges the transport. Programs draw asynchronously, so a caller waiting for specific output should poll for that output.

### Screens and dialogs

`ansi.render(ansi_text)` produces the same structure returned by a styled screen read.

```json
{
  "text": "ready",
  "lines": [[["ready", 1]]],
  "styles": [{}, {"fg": "#00bc00", "b": true}],
  "theme": {"fg": "#24292f", "bg": "#ffffff"}
}
```

Each line contains ordered `[text, styleIndex]` runs. Style zero is always `{}`. Styles can have `fg` and `bg` hex colours and boolean `b`, `i`, `u`, `s` for bold, italic, underline, and strike. Dim, reverse and hidden are resolved into colours. Plain text trims trailing whitespace. Runs retain spaces that paint a background or decoration. `ansi.apply(pen, sgr_body)`, `sgr(pen)`, `style(pen)`, and `has_background(pen)` expose the pen operations used by the emulator.

`vt.Screen(cols=160, rows=48, reply=None, history=5000, term_name="teletty")` consumes incrementally decoded UTF-8 via `feed(bytes)`. Read using `text(history=False, colours=False)`. The reply callback receives strings for terminal queries, including XTVERSION. Screen modes, title, alternate screen, cursor movement, scroll regions, wide characters, and cell attributes are tracked by the emulator.

`prompts.parse(text)` returns `None` or a dialog.

```json
{
  "digest": "7b649c1c637eb121",
  "title": "Choose?", "body": ["Choose?"],
  "options": [
    {"index": 0, "label": "Red", "current": true, "key": "1"},
    {"index": 1, "label": "Blue", "current": false, "key": "2"}
  ],
  "hint": "Enter to confirm"
}
```

The digest is the first 16 hex characters of SHA-256 over compact UTF-8 JSON containing `[title, body, optionLabels]`. Moving the cursor or changing the hint preserves the digest. `prompts.answer(prompt, digest, option, messages=...)` returns a key list. A single numbered shortcut from 1 through 9 sends that digit. Other choices move from the current row with arrows and finish with Enter. `Terminal.answer` performs the read and the send. A `PromptError` carries `code`, `detail`, and `status`, with 409 for a stale or absent dialog and 400 for a bad option.

### Keys

`keys.PUBLIC` contains the 23 names below. `keys.validate(names)` checks public input. Low-level transports also accept single printable characters, including dialog shortcuts 5–9. `keys.TMUX_KEYS`, `keys.PTY_KEYS`, `keys.ARROWS`, and `keys.pty_bytes(key, application=False)` expose the encodings.

| Public names | tmux | PTY bytes |
| --- | --- | --- |
| `enter esc tab shift+tab` | `Enter Escape Tab BTab` | CR, ESC, TAB, `ESC [ Z` |
| `space backspace` | `Space BSpace` | Space, DEL |
| `up down left right` | `Up Down Left Right` | `ESC [ A/B/D/C` in normal mode, `ESC O A/B/D/C` in application mode |
| `pageup pagedown` | `PPage NPage` | `ESC [ 5 ~` and `ESC [ 6 ~` |
| `1 2 3 4 y n /` | Literal character | Literal character |
| `ctrl+c ctrl+d ctrl+o ctrl+t` | `C-c C-d C-o C-t` | Hex `03 04 0f 14` |

## Backends and daemon

`teletty.backends.TerminalBackend` defines `open(spec)`, `alive(handle)`, `screen(handle, colours=False)` for history, `glance(handle)` for the plain viewport, `preview(handle)` for the viewport with ANSI where supported, `submit(handle, text)`, `keys(handle, keys)`, `type(handle, text, paste=False)`, `state(handle)`, `close(handle)`, and `attach(handle)`.

A launch spec contains `session`, `name`, `cwd`, `argv`, and `env`. Herdr also accepts `kind` and `workspace`. Preserve the returned handle together with the configuration of its host when reconnecting. A handle contains IDs local to that host.

| Constructor | Handle and behaviour |
| --- | --- |
| `HeadlessBackend(data_dir, cols=160, rows=48, namespace="teletty", daemon=(sys.executable, "-m", "teletty.ptyd"), daemon_args=(), *, term_name=None, exit_note=None, messages=...)` | `{id, pid, session, name}`. Open probes the private daemon and starts it if absent. Reads and reconnects use only the existing socket. Short printable input up to 64 characters travels as keys. Other text travels as one paste. |
| `TmuxBackend(executable, socket, runner=None, identity_option="@teletty_id", config=None, *, buffer_prefix="teletty-", messages=...)` | `{session, window, pane, identity}`. The standalone runner uses `-L socket -f config`, with an empty config by default. An injected `runner(*args, input=...)` returns a completed process and owns the tmux invocation. Session, window, pane and identity must match before use. A matching dead pane remains readable. |
| `HerdrBackend(client, ready_timeout=20, *, messages=None)` | `{workspace, tab, pane, session, terminal?}`. Open uses the workspace's initial tab, or creates a tab in an existing group. Herdr starts a host-supported `kind` and receives `argv[1:]` as arguments. The defaults for kind and workspace label are the executable basename and terminal name. Direct typing is unavailable. |

Tmux starts a placeholder running `/bin/sleep 60`, sets the pane identity and `remain-on-exit`, then uses `respawn-pane -k` with the requested arguments and environment. History uses `capture-pane -J -S -1500`. Submit uses a unique named buffer, `paste-buffer -p -r -d`, and `send-keys Enter`.

Closing a managed tmux handle removes only its verified pane. For programs with existing named sessions, `TmuxBackend` provides `has_session(name)`, `launch_session(name, command, cwd=..., env=...)`, `capture_session(name)`, `session_text(name, text)`, `session_keys(name, keys)`, `attach_session(name)` and `kill_session(name)`. Each operation on an existing session uses an exact session target.

Headless and tmux return `{status, seq, since}` from `state()`. Status is `None` while live or `"exited"` after exit. A headless decoder failure gives `"failed"` and an `error` message. Live herdr state includes the host status, completion sequence, `since`, `session`, `ready`, and `terminal`. Herdr checks its stored terminal ID before reading, sending input or closing the tab.

`binary(name, explicit="", exclude=())` accepts all executable locations by default. An application can exclude case-insensitive substrings or pass a predicate on a `Path`. Both lexical and resolved paths are checked. The standalone tmux attach command uses the resolved executable.

### The headless wire protocol

Run `python -m teletty.ptyd SOCKET [--log FILE] [--foreground] [--term-name NAME] [--exit-note TEXT]` or use `teletty ptyd` with the same arguments. The exit note accepts the literal placeholder `{code}`. The daemon keeps final output from exited programs until explicit close and exits after 600 seconds without entries or pending kills.

`ptyd_socket(data_dir, namespace="teletty")` returns the absolute `<data_dir>/ptyd.sock` when it is under 100 characters and its encoded pathname fits with a terminating NUL in 104 bytes on macOS or 108 on Linux. Otherwise it returns `<tmpdir>/<namespace>-<uid>/<digest>.sock`, where `digest` is the first 16 hex characters of SHA-256 of the absolute socket path encoded as UTF-8. The daemon locks `<socket>.lock` before replacing a stale socket.

Each operation uses a fresh Unix stream connection, one UTF-8 JSON request followed by LF, and one JSON response followed by LF. Responses merge the listed result fields with `{"ok":true}`. State fields are at the top level.

The wire protocol matches Papertown's for well-formed requests. Malformed requests use teletty's error text.

A decoder failure freezes that terminal's screen, appends a diagnostic line and rejects subsequent input. The daemon continues to drain its PTY and supervise its child until the child exits or the owner closes the terminal.

| `op` | Request fields | Success fields |
| --- | --- | --- |
| `ping` | None | `pid` of the daemon, `terms` count |
| `open` | `argv` and optional `name, cwd, env, cols, rows` | State |
| `list` | None | `terms` array of State |
| `state` | `id` | State |
| `screen` | `id` and optional `history, colours` booleans, both default false | State plus `text`, with ANSI when requested |
| `paste` | `id`, optional `text` and `enter`, defaulting to empty and false | None |
| `keys` | `id` and optional `keys` array | None |
| `close` | `id` | None |

State is `{id, name, pid, alive, code, started, output_at, bytes, bracketed, title}`. Here `pid` identifies the child, `code` is null while running, timestamps are Unix seconds, and `bytes` counts process output. A missing entry or input to an exited program returns `{"ok":false,"gone":true,"message":"..."}`. Other failures use `{"ok":false,"message":"..."}`. Python clients expose stable error codes locally.

The headless backend removes inherited variables whose names start with `TMUX`, `TERM_PROGRAM`, `TERM_SESSION_ID`, `ITERM_`, `KITTY_`, `WEZTERM_`, `ALACRITTY_`, `GHOSTTY_`, `VTE_VERSION`, `CMUX_`, `HERDR_`, `WINDOWID`, `COLUMNS`, or `LINES`. It applies `TERM=xterm-256color`, `COLORTERM=truecolor`, then explicit launch overrides. Paste normalises CRLF to LF. With bracketed paste enabled, it strips embedded end markers and wraps the body with the terminal's paste delimiters. Enter follows a submitted paste by 100 ms. Named keys are spaced by 30 ms.

### Herdr client and feed

`Herdr(socket, enabled=True, timeout=2.0, *, messages=...)` speaks protocol 22 over a Unix socket. Each call opens a connection and checks the reply's request ID. `call(method, params, timeout=None)` returns the result object. `agents()` lists agents and `get(target, timeout=None)` retrieves an agent by pane or host name. `read(target, lines=200, colours=False)` requests recent unwrapped history and falls back to a visible read when the host reports `agent_not_idle`. `prompt(target, text)` and `keys(target, names)` send one request each. A lost input acknowledgement is surfaced to the caller.

`Feed(client, callback)` starts a subscription thread. It delivers host events and synthetic `connected` and `disconnected` events as dictionaries with `event` and `data`. `follow(set_of_pane_ids)` replaces the per-pane status subscriptions. `live` indicates an active subscription and `close()` disconnects and joins the thread. Reconnect backoff grows from one to 30 seconds.

## HTTP API

Install with `python -m pip install '.[http]'` from this checkout. `teletty serve` binds `127.0.0.1:31650` by default. Supply `--host`, `--port`, `--data-dir`, and `--token` as needed. A configured token requires `Authorization: Bearer <token>` on every API route, including health. Static files are public. The root serves the packaged `static/index.html` and its assets when available, or an HTML note otherwise.

For an existing FastAPI application use `app.include_router(router(fleet, token=...))`. The router supplies the `/api` prefix, bearer authentication and error translation. `create_app(fleet=None, *, settings=None, token=None, static_dir=...)` includes the router, UI and lifespan. An explicit token overrides the token in settings.

| Method and path | Request | Success response |
| --- | --- | --- |
| `GET /api/health` | — | `{"ok":true,"app":"teletty","version":"0.1.0"}` |
| `GET /api/backends` | — | `{"headless":{"ok":true,"note":""},"tmux":{…},"herdr":{…}}` |
| `GET /api/terminals` | — | `{"terminals":[Info, …]}` |
| `POST /api/terminals` | `{"argv":["/bin/sh"],"name"?:str,"cwd"?:str,"env"?:{str:str},"backend"?:"headless"\|"tmux"\|"herdr"}` | Info |
| `GET /api/terminals/{id}` | Boolean query parameters `styled` and `history`, both default to 0 | `{"terminal":Info,"text":str,"prompt":Dialog or null}`, plus `lines, styles, theme` when styled. The dialog always describes the visible viewport. |
| `GET /api/screens` | — | `{"screens":{id:StyledScreen or {"error":str}, …}}` |
| `POST /api/terminals/{id}/keys` | `{"keys":["esc"]}`, 1–32 public names | `{"ok":true}` |
| `POST /api/terminals/{id}/type` | `{"text":"hello","paste":false}`, 1–20000 characters, paste optional | `{"ok":true}` |
| `POST /api/terminals/{id}/submit` | `{"text":"echo hi"}` | `{"ok":true}` |
| `POST /api/terminals/{id}/prompt` | `{"digest":"…","option":0}`, zero-based integer | `{"ok":true}` |
| `DELETE /api/terminals/{id}` | — | `{"ok":true}` |

`packed(request, data)` returns compact UTF-8 JSON. When the uncompressed body reaches 4096 bytes and the client accepts gzip, it uses compression level 5 and sends `Content-Encoding: gzip` and `Vary: Accept-Encoding`. A host that negotiates compression itself can pass `compress=True` or `False`. In that mode only compressed responses get the two headers.

API operation errors contain `{"detail":str,"code":str}`. Invalid credentials return 401, unknown terminal IDs return 404, and invalid request bodies or query parameters return 422. A changed or absent dialog returns 409 (`stale_prompt`). An invalid option on a matching dialog returns 400 (`bad_option`), including a boolean, a numeric string, or an out-of-range integer. Other invalid actions such as unknown keys and unsupported direct typing return 400. Registry I/O errors return 500. A headless startup/connection failure or unreachable herdr host can return 503.

## Configuration and CLI

`Settings()` provides the installation defaults. `Settings.from_env(**overrides)` applies environment variables and then explicit values. Environment names use `TELETTY_` followed by the uppercase field name. CLI flags use lowercase names with hyphens. The two common options `--data-dir` and `--backend` can appear before or after the subcommand. A stored terminal always uses its own recorded backend.

| Setting | Default |
| --- | --- |
| `data_dir` | `$XDG_STATE_HOME/teletty` or `~/.local/state/teletty` |
| `host`, `port`, `token` | `127.0.0.1`, `31650`, empty |
| `backend`, `app_name` | `headless`, `teletty` |
| `cols`, `rows` | Headless size 160 × 48 |
| `namespace`, `term_name` | `teletty` for both |
| `exit_note` | `[process exited with code {code}]` |
| `daemon`, `daemon_args` | Current interpreter with `-m teletty.ptyd`, empty additional list |
| `tmux_executable`, `tmux_socket`, `tmux_config` | `tmux` on PATH, `teletty`, `/dev/null` |
| `tmux_identity_option`, `tmux_buffer_prefix` | `@teletty_id`, `teletty-` |
| `shim_exclusions` | `[]` |
| `herdr_socket`, `herdr_enabled` | `~/.config/herdr/herdr.sock`, true |
| `herdr_timeout`, `herdr_ready_timeout` | 2 and 20 seconds |
| `messages` | English catalog |

List settings accept a JSON string array or a shell-quoted argument string. The daemon receives `SOCKET --log FILE` followed by `daemon_args`. For example, use `--daemon-args='["--term-name","Fixture"]'`. Use `--no-herdr-enabled` to disable herdr. Host settings and daemon flags must refer to the same host when reopening a registry. A running daemon keeps its startup settings.

All teletty-defined operation errors derive from `TelettyError`. `BackendError` covers local transports, `Stopped` identifies a missing daemon or terminal at the headless RPC boundary, and `HerdrError` preserves the host's original error code. Inspect `exc.code` for application decisions. `Messages({"stale_prompt": "Read the dialog again."})` overrides individual messages. Pass it to a fleet, terminal or transport, or supply it through `Settings`. The catalog includes labels, CLI descriptions, and error templates with named placeholders. A host can override `tmux_exec_failed`, `tmux_close_failed`, or `daemon_exec_failed` to display the original `{error}` for those operations. `herdr_unknown_code` supplies the displayed code when the host omits it. Use a JSON object for `TELETTY_MESSAGES` or `--messages`. The complete list of keys and placeholders is in the configuration module. [English catalog](../src/teletty/config.py)

| CLI command | Effect |
| --- | --- |
| `teletty serve` | Start the HTTP API and static UI. |
| `teletty ptyd SOCKET [--log FILE] [--foreground] [--term-name NAME] [--exit-note TEXT]` | Run the standalone daemon. |
| `teletty open [--name NAME] [--cwd DIR] -- PROGRAM [ARG ...]` | Open a terminal and print its ID. |
| `teletty ls` | Print the Info array as JSON. |
| `teletty screen ID [--styled] [--history]` | Print plain text, or a JSON screen with `--styled`. |
| `teletty keys ID NAME [NAME ...]` | Send one or more named keys. |
| `teletty type ID TEXT [--paste]` | Type or paste without submitting. |
| `teletty send ID TEXT` | Submit the text. |
| `teletty close ID` | Close the terminal and remove the stored handle. |

Use `uv run --frozen pytest -q` to run the suite. The optional compatibility fixture uses the interpreter at `$TELETTY_PAPERTOWN_SERVER/.venv/bin/python` and starts that checkout's daemon on a fresh temporary socket.
