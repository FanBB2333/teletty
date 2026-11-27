# teletty

teletty runs interactive programs in real terminals. You can type into a shell, read a full-screen TUI in colour, or answer a dialog from Python, the command line, or a browser. A fleet can hold terminals on the built-in headless PTY host, a private tmux server, and herdr.

## Install

From this checkout, use Python 3.11 or later on macOS or Linux. The Python core uses the standard library. Install the HTTP extra for the server and browser UI.

```sh
python -m pip install '.[http]'
teletty serve
```

Open `http://127.0.0.1:31650/`. The default data directory is `$XDG_STATE_HOME/teletty`, falling back to `~/.local/state/teletty`. Supply `--data-dir` to choose another registry. Set `TELETTY_TOKEN` or pass `serve --token TOKEN` to require a bearer token on every API route.

To run from a development checkout with the locked dependencies, use `uv sync --frozen` and `uv run --frozen teletty serve`. For a Python or CLI installation without the server, use `python -m pip install .`.

## Drive a terminal

The CLI uses the same local registry as the server. Each command also works while the server is stopped.

```sh
id=$(teletty open -- /bin/sh)
teletty send "$id" 'echo hi'
teletty screen "$id" --styled
teletty close "$id"
```

A short-lived program keeps its final screen until you close the terminal. This Python example waits for that screen before reading its colours.

```python
import time
from teletty import Fleet

fleet = Fleet.from_settings()
info = fleet.open(["/bin/sh", "-c", r"printf '\033[32mhello\033[0m\n'"])
try:
    term = fleet.terminal(info["id"])
    while term.alive():
        time.sleep(0.02)
    screen = term.preview()
    text, style = screen["lines"][0][0]
    print(text, screen["styles"][style])
finally:
    fleet.close(info["id"])
```

## Behaviour

- Programs run their interactive interface in a PTY. Typing, bracketed paste, named keys, and dialog answers go through the terminal. Submitting text includes a separate Enter.
- Reading a screen never sends input. An application can inspect a dialog and explicitly answer it using the digest of the screen it saw.
- Terminals survive CLI, fleet, and HTTP server shutdown. A new fleet uses the stored handles. Explicit close releases a terminal.
- Host settings, branding, and English messages are configurable. The package leaves program selection, accounts, and workflow policy to its caller.

The Python reference includes the HTTP routes, configuration, and daemon protocol. The design describes the shared contracts for Python, web, and Swift. [Python and HTTP reference](docs/python.md) · [Design](docs/design.md) · [Web](docs/web.md) · [Swift](docs/swift.md) · [All documentation](docs/)
