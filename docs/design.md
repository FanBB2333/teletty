# teletty — design

teletty runs interactive terminal programs (AI coding CLIs above all) in real terminals and drives them the way a person
would: it types into the terminal and reads the screen back. It keeps many terminals at once on three backends, renders
their screens with colour for a browser or a native app, recognises dialogs drawn on a screen and answers them with keys,
and ships the pieces to show all of this on the web (React) and in a SwiftUI app (iOS, iPadOS, macOS).

It is extracted from Papertown (`~/repos/papertown`), which keeps everything about *who* runs in a terminal and *why*:
employees, projects, which CLI to launch with which arguments and accounts, hooks, the CLI's own session logs, message
queues, read receipts. teletty knows terminals, not agents.

## Rules carried over from Papertown

1. **Real TUI, real keys.** A program runs its full interactive interface in a real PTY (tmux, the headless daemon, or
   herdr). Every action is real input: text is typed or bracket-pasted, Enter is a separate key, stop is Esc, a dialog is
   answered with digits or arrows and Enter. teletty never talks to a program through an SDK, an API proxy or a batch mode.
2. **Reading is side-effect free.** Reading a screen never changes state, delivers input or advances anything. Policies
   that react to a screen belong to the application.
3. **A terminal outlives the server.** Shutting down a teletty server, a `Fleet` or a backend object never closes a
   terminal. Only an explicit `close` does. On start, stored handles are reconnected, never relaunched.
4. **No branding or locale inside the core.** Names, socket namespaces, tmux option names and every user-visible string
   are parameters with English defaults. Papertown supplies its existing identity, exit note and application messages.
5. **Configuration in one place.** Defaults are defined once (`teletty/config.py`), overridable by `TELETTY_*` environment
   variables and command-line flags. No port, path or executable is hard-coded anywhere else.

## Repository layout

```
teletty/
  LICENSE                MIT, "Copyright (c) 2026 L1ght" (same as Papertown)
  README.md
  pyproject.toml         Python package "teletty" (src layout), Python >= 3.11, no runtime dependencies;
                         extra "http" = fastapi + uvicorn; console script `teletty`
  uv.lock                locked against https://pypi.org/simple
  src/teletty/
    __init__.py          version and the public names below
    config.py            defaults + TELETTY_* overrides
    keys.py              the public key vocabulary and its encodings (tmux names, PTY bytes)
    vt.py                the VT emulator used by the headless daemon
    ansi.py              SGR parsing and the styled-screen encoder (`render`)
    prompts.py           dialog recognition (`parse`) and answering (`answer`), `PromptError`
    ptyd.py              the headless PTY daemon (`python -m teletty.ptyd`)
    herdr.py             herdr RPC client and event feed
    backends.py          TerminalBackend, TmuxBackend, HeadlessBackend, HerdrBackend, BackendError, Stopped, binary, ptyd_socket
    terminal.py          Terminal: operations on one (backend, handle)
    fleet.py             Fleet: a registry of many terminals with a pluggable Store (JsonStore by default)
    http.py              optional FastAPI router over a Fleet, and `packed()` (compact JSON, gzip)
    cli.py               `teletty serve | ptyd | open | ls | screen | keys | type | send | close`
    static/              the built standalone web UI served by `teletty serve` (generated from web/app, committed)
  tests/
  web/                   npm package "@teletty/web" (React 18 components, hooks, types, client, CSS) + app/ (standalone UI)
  Package.swift          Swift package "teletty", library product "TelettyKit" (iOS 16, macOS 13)
  swift/Sources/TelettyKit/
  swift/Tests/TelettyKitTests/
  docs/                  design.md (this file), python.md, web.md, swift.md, papertown.md
```

## Contracts that must not change

These are what already-running terminals and existing clients depend on. The extraction keeps every one of them.

- **ptyd wire protocol** is identical for well-formed requests. Teletty supplies the error text for malformed requests.
  An `open` missing `argv` receives `{"ok":false,"message":"Invalid request."}` by default.
  Each connection carries one operation with one JSON object per line. The operations are `ping, open, list, state, screen,
  paste, keys, close` with the exact request and response fields, `gone` errors, and the State object
  `{id,name,pid,alive,code,started,output_at,bytes,bracketed,title}`. A decoder failure retains the screen with a
  one-line note and adds an `error` field for that terminal. The direct socket is `<data_dir>/ptyd.sock` when it is
  under 100 characters and its encoded pathname plus its terminator fits `sun_path`. Longer paths use
  `<tmpdir>/<namespace>-<uid>/<sha256(path)[:16]>.sock` (Papertown's namespace is
  `papertown`). Lock file `<socket>.lock`. Timing: Enter 100 ms after a paste, 30 ms between named keys. Environment
  stripping list and `TERM=xterm-256color`, `COLORTERM=truecolor`. Idle exit after 600 s with no entries.
- **tmux**: `-L <socket>` and `-f <config>` supplied by the caller; pane identity option name supplied by the caller
  (Papertown: `@papertown_id`, teletty default `@teletty_id`); handle `{session, window, pane, identity}`; launch via
  `new-session/new-window ... /bin/sleep 60` then `respawn-pane -k`; `remain-on-exit`; history `-S -1500 -J`;
  submit via a named buffer + `paste-buffer -p -r -d` + `send-keys Enter`.
- **herdr**: protocol 22 methods and parameters exactly as Papertown calls them; handle
  `{workspace, tab, pane, session, terminal?}`.
- **Styled screen** `{text, lines: [[ [text, styleIndex], ... ], ...], styles: [{fg?, bg?, b?, i?, u?, s?}], theme: {fg, bg}}`
  with `styles[0] == {}`.
- **Dialog** `null | {digest, title, body: [str], options: [{index, label, current, key}], hint}` and the digest
  algorithm; answering re-reads the visible screen and checks the digest (409 on mismatch, 400 on a bad option).
- **Keys**: the 23 public names `enter esc tab shift+tab space backspace up down left right pageup pagedown 1 2 3 4 y n /
  ctrl+c ctrl+d ctrl+o ctrl+t`, their tmux names and PTY bytes (arrows follow application cursor mode). Low-level
  backends keep accepting any single printable character (dialog answers can send 5–9).

## Python API

```python
from teletty import keys, ansi, prompts, vt
from teletty.backends import (TerminalBackend, TmuxBackend, HeadlessBackend, HerdrBackend,
                              BackendError, Stopped, binary, ptyd_socket)
from teletty.herdr import Herdr, HerdrError, Feed
from teletty.terminal import Terminal
from teletty.fleet import Fleet, Store, JsonStore
from teletty.http import router, packed          # needs the "http" extra
```

- `TerminalBackend` keeps Papertown's interface: `open(spec) -> handle`, `alive`, `screen(handle, colours)`, `glance`,
  `preview`, `submit`, `keys`, `type(handle, text, paste)`, `state`, `close`, `attach`. Spec:
  `{session, name, cwd, argv, env, kind?, workspace?}`.
- Constructors take every environment-specific value explicitly: `TmuxBackend(executable, socket, runner=None,
  identity_option="@teletty_id", config=None)`, `HeadlessBackend(data_dir, cols=160, rows=48, namespace="teletty",
  daemon=[sys.executable, "-m", "teletty.ptyd"], daemon_args=[])`, `HerdrBackend(client, ready_timeout=20)`,
  `Herdr(socket, enabled=True, timeout=2.0)`. Error messages raised by teletty are English and carry a stable `code`
  attribute so an application can show its own words.
- `ptyd` options: `socket`, `--log`, `--foreground`, `--term-name` (XTVERSION reply; default `teletty`),
  `--exit-note` (line written when the program exits, `{code}` placeholder; default `[process exited with code {code}]`).
- `Terminal(backend, handle)`: `screen(history=False, styled=False) -> {text, lines?, styles?, theme?}`, `preview()`
  (visible, styled), `prompt() -> dict | None` (visible screen), `answer(digest, option)`, `keys(names)` (validated
  against `keys.PUBLIC`), `type(text, paste=False)`, `submit(text)`, `state()`, `alive()`, `close()`, `attach()`.
- `Fleet(store, backends)`: `open(argv, name=None, cwd=None, env=None, backend="headless") -> Info`, `get(id)`,
  `list()`, `terminal(id) -> Terminal`, `screens(ids=None) -> {id: screen | {"error": str}}` (each read isolated),
  `close(id)`. `Store` is a small protocol (`all, get, put, delete`); `JsonStore(path)` writes atomically.
  Info includes `id, name, backend, cwd, argv, created, status, typing, attach`. Status is `running`, `exited`,
  `failed` or `unavailable`. Unavailable records include an `error` message.

## HTTP API (`teletty serve`, `teletty.http.router`)

Same screen and dialog shapes as Papertown's, so the same web and Swift components work against either.

| Method and path | Request → response |
|---|---|
| `GET /api/health` | `{ok: true, app: "teletty", version}` |
| `GET /api/backends` | `{tmux: {ok, note}, headless: {ok, note}, herdr: {ok, note}}` |
| `GET /api/terminals` | `{terminals: [Info]}` |
| `POST /api/terminals` | `{argv: [str], name?, cwd?, env?, backend?: "headless"\|"tmux"\|"herdr"}` → `Info` |
| `GET /api/terminals/{id}?styled=0&history=0` | `{terminal: Info, text, lines?, styles?, theme?, prompt}` |
| `GET /api/screens` | `{screens: {id: Screen \| {error}}}` — visible, styled, one failure never fails the rest |
| `POST /api/terminals/{id}/keys` | `{keys: [name]}` (1–32 public names) → `{ok: true}` |
| `POST /api/terminals/{id}/type` | `{text, paste?: false}` (1–20000 chars) → `{ok: true}` |
| `POST /api/terminals/{id}/submit` | `{text}` → `{ok: true}` (paste, then Enter) |
| `POST /api/terminals/{id}/prompt` | `{digest, option: int}` → `{ok: true}`; 409 stale dialog, 400 bad option |
| `DELETE /api/terminals/{id}` | → `{ok: true}` (closes the terminal) |

Responses are compact UTF-8 JSON, gzipped at 4096 bytes or more when the client accepts it (`packed`). `teletty serve`
binds `127.0.0.1` by default; `--token` (or `TELETTY_TOKEN`) requires `Authorization: Bearer <token>` on every `/api`
route. Default port 31650 and data dir `$XDG_STATE_HOME/teletty` (`~/.local/state/teletty`), both from `config.py`.

## Web package `@teletty/web`

React 18 as a peer dependency, TypeScript sources exported directly (`exports` → `src/index.ts`) plus `styles.css`.
No dependency on Kumo, routing, i18n libraries or any global CSS of an application.

- Types: `ScreenStyle, StyledScreen, ScreenNow, TermPrompt, TermOption, KeyName, KEYS`.
- Rendering: `StyledLines` (runs, blank-line collapsing, trailing-blank trimming), `styledOf`, `tail`, `tailOf`.
- Input: `keyName(event)`, `useTyper(send)` (ordered queue of text, paste and named keys; merges adjacent text; clears the
  queue on failure; redraw callback 150 ms after draining), `TerminalScreen` (focusable `<pre class="terminal-screen">`,
  keyboard and paste capture with the `data-typing` marker, follow-the-bottom within 60 px).
- Dialogs: the behaviour of answering a dialog (numbered shortcuts, busy, error) as a hook plus an unstyled default view;
  an application can render its own dialog chrome around it.
- Wall: `ScreenWall` (grid of tiles: header slot, styled preview of the last lines, footer slot, selection) and
  `useScreens(read, intervalMs)` (reads after the previous read settles, skips while `document.hidden`, keeps the last
  good wall on failure, stops on unmount).
- Client: `createClient(baseUrl, token?)` for the HTTP API above.
- CSS: the existing class names are kept (`terminal-screen`, `tw-*`, …) so applications that already style them keep
  their look. Colours and fonts come from CSS custom properties with neutral fallbacks.
- Every user-visible string is a prop (`labels`) with an English default.

`web/app/` is the standalone UI for `teletty serve`: the wall, one terminal with keyboard input and a key bar, dialogs,
open and close. `pnpm --dir web build:app` writes it to `src/teletty/static/`.

## Swift package `TelettyKit`

`Package.swift` at the repository root (so the repository is usable as a remote SwiftPM dependency), sources in
`swift/Sources/TelettyKit`, iOS 16 and macOS 13, no dependencies.

- Models (public, `Codable`/`Decodable`, `Sendable`, `Equatable`, with public initialisers): `ScreenRun` (decodes the
  `[text, styleIndex]` pair), `ScreenStyle`, `ScreenTheme`, `StyledScreen`, `ScreenNow`, `ScreensNow`, `TermOption`,
  `TermPrompt`.
- Rendering: `ScreenText.line(runs, styled, size)`, `ScreenText.color(hex)`, `ScreenText.shownLines`, `ScreenText.tail`
  (guard negative and out-of-range style indexes).
- Input: `TerminalInput`, `TerminalTyper`, `TerminalClipboard`, `TerminalKeyboard` (UIKit and AppKit).
- Views: `TerminalScreenView` (styled screen, wrap, size, follow), `TerminalKeyGrid` (labels and send closure injected),
  `ScreenPreview` (a wall tile's screen).
- `TelettyClient` (URLSession, async) for the HTTP API above.
- Strings are parameters with English defaults; no dependency on an application's store, localisation or appearance.

## How Papertown uses it

teletty lives next to Papertown: `~/repos/teletty` beside `~/repos/papertown`. Papertown refers to that checkout by path
in all three toolchains, so an edit in teletty shows up in Papertown at once:

- Python: `server/pyproject.toml` depends on `teletty`, with `[tool.uv.sources] teletty = { path = "../../teletty",
  editable = true }`.
- Web: `web/package.json` depends on `"@teletty/web": "link:../../teletty/web"`; Vite dedupes React and allows the
  directory.
- Swift: `ios/Package.swift` has `.package(path: "../../teletty")` and PapertownUI depends on `TelettyKit`.
- `teletty.lock` at Papertown's root records the teletty repository URL and the commit Papertown was last checked with;
  `scripts/teletty.sh setup | status | pin` clones the sibling checkout when it is missing, reports whether it matches,
  and records the current commit.
