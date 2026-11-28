<a id="readme-top"></a>

<div align="center">

<img src="web/app/public/logo.svg" width="88" alt="teletty">

# teletty

**teletty runs interactive programs in real terminals and drives them from Python, the command line, a browser, or SwiftUI.**

[![License][license-shield]][license-url]
[![Python][python-shield]][python-url]
[![React][react-shield]][react-url]
[![SwiftUI][swift-shield]][swift-url]

[Python and HTTP reference](docs/python.md) · [Web](docs/web.md) · [Swift](docs/swift.md) · [Design](docs/design.md) · [Report a bug](https://github.com/FanBB2333/teletty/issues/new?labels=bug)

</div>

## Table of contents

1. [About the project](#about-the-project)
2. [Getting started](#getting-started)
3. [Usage](#usage)
4. [Documentation](#documentation)
5. [Development](#development)
6. [Contributing](#contributing)
7. [License](#license)
8. [Acknowledgments](#acknowledgments)

## About the project

teletty runs interactive programs in real terminals and drives them the way a person does, through their own terminal interface and the keyboard. Nothing sits between your code and the program: no proxy and no SDK. A full-screen TUI such as an AI coding CLI behaves exactly as it does when you use it yourself. teletty was extracted from [Papertown](https://github.com/FanBB2333/papertown), which runs its AI agents this way and includes teletty as a git submodule.

### How it works

- **Three terminal hosts.** A fleet runs terminals on three backends: a built-in headless PTY daemon (the default, which needs nothing else), a private [tmux](https://github.com/tmux/tmux) server, and [herdr](https://github.com/herdrdev/herdr). If one host cannot be reached, listing still returns every terminal, each unreachable one with its own error.
- **Fleet registry.** A fleet keeps a registry of terminals that survive the CLI, the fleet, and the HTTP server shutting down. A new fleet reconnects using the stored handles, and only an explicit close releases a terminal.
- **Styled screen reads.** Reading never sends input. Screens come as plain text or styled output (lines of runs, a style table, and a theme with foreground and background), optionally with scrollback history.
- **Keys, typing, and paste.** Input supports typing, bracketed paste, 23 named keys (`enter`, `esc`, `tab`, `shift+tab`, `space`, `backspace`, arrows, `pageup`, `pagedown`, `1`, `2`, `3`, `4`, `y`, `n`, `/`, `ctrl+c`, `ctrl+d`, `ctrl+o`, `ctrl+t`), and submitting text with a separate Enter.
- **Dialogs with digests.** teletty recognises a permission or choice dialog on screen (title, body, options, and hint) and gives it a digest. An answer names the digest of the screen it saw and the zero-based option, so a stale answer is refused.
- **Host branding and messages.** Host apps can override names, messages (an English catalog by default), and sockets so an app can keep its own branding and language. teletty leaves program choice, accounts, and workflow to its caller.

### What is in the repository

- **Python core and server.** `src/teletty` holds the backends, VT emulator, dialog detection, fleet registry, and `teletty` CLI using only the Python standard library. The optional `http` extra adds the HTTP API and a standalone browser page with a wall of live screens, a terminal view with a key bar, and dialog answering.
- **React web package.** `@teletty/web` in `web/` provides React 18 components and hooks (a live screen, typing, a key bar, a wall of screens, and the dialog), TypeScript types, and a fetch client. It exports TypeScript sources, and `teletty serve` ships a standalone app built from them.
- **SwiftUI package.** `TelettyKit` (a SwiftPM package at `Package.swift` with sources in `swift/`) provides SwiftUI views for iOS 16+ and macOS 13+: the screen, previews, hardware and on-screen keyboards, a key grid, wall polling, and dialog state. It also includes `TelettyClient`, an async HTTP client.

### Built with

- [Python](https://www.python.org/) 3.11+ standard library for the core and CLI, with [FastAPI](https://fastapi.tiangolo.com/) and Uvicorn for the `http` extra
- [React](https://react.dev/) 18 and [TypeScript](https://www.typescriptlang.org/) for `@teletty/web` and the standalone browser UI
- [SwiftUI](https://developer.apple.com/swiftui/) (iOS 16+ and macOS 13+) for `TelettyKit`
- [uv](https://docs.astral.sh/uv/) and [pnpm](https://pnpm.io/)

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## Getting started

teletty requires Python 3.11 or later on macOS or Linux. It is not published to PyPI or npm yet, so install it from a checkout or add the repository as a git submodule.

```sh
git clone https://github.com/FanBB2333/teletty.git
cd teletty
python -m pip install '.[http]'
teletty serve
```

Open `http://127.0.0.1:31650/`. The default data directory is `$XDG_STATE_HOME/teletty`, falling back to `~/.local/state/teletty`, changed with `--data-dir`. Set `TELETTY_TOKEN` or pass `serve --token TOKEN` to require a bearer token on every API route. Settings come from `TELETTY_*` environment variables and CLI flags.

From a development checkout with locked dependencies, run `uv sync --frozen` and `uv run --frozen teletty serve`. Without the server, install with `python -m pip install .`.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## Usage

### Command line

The CLI uses the same local registry as the server and works while the server is stopped.

```sh
id=$(teletty open -- /bin/sh)
teletty send "$id" 'echo hi'
teletty screen "$id" --styled
teletty close "$id"
```

| CLI command | Effect |
| --- | --- |
| `teletty serve` | Start the HTTP API and static UI. |
| `teletty ptyd SOCKET [--log FILE] [--foreground] [--term-name NAME] [--exit-note TEXT]` | Run the standalone daemon. |
| `teletty open [--name NAME] [--cwd DIR] -- PROGRAM [ARG ...]` | Open a terminal and print its ID. |
| `teletty ls` | Print the terminals as JSON. |
| `teletty screen ID [--styled] [--history]` | Print plain text, or a JSON screen with `--styled`. |
| `teletty keys ID NAME [NAME ...]` | Send one or more named keys. |
| `teletty type ID TEXT [--paste]` | Type or paste without submitting. |
| `teletty send ID TEXT` | Submit the text. |
| `teletty close ID` | Close the terminal and remove the stored handle. |

### Python

A short-lived program keeps its final screen until you close the terminal. This example waits for that screen before reading its colours:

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

### HTTP API

- Health and backends: `GET /api/health`, `GET /api/backends`
- Terminals and screens: `GET /api/terminals`, `POST /api/terminals`, `GET /api/terminals/{id}` (query `styled`, `history`), `GET /api/screens`, `DELETE /api/terminals/{id}`
- Input and dialogs: `POST /api/terminals/{id}/keys`, `POST /api/terminals/{id}/type`, `POST /api/terminals/{id}/submit`, `POST /api/terminals/{id}/prompt` (answer a dialog)

### Web and Swift clients

`@teletty/web` takes `react` and `react-dom` `^18.3.1` as peer dependencies. Import `@teletty/web/styles.css` once:

```tsx
import { TerminalScreen, createClient, styledOf, useTyper, type TerminalDetail } from '@teletty/web';
import '@teletty/web/styles.css';
```

`TelettyKit` talks to the server from iOS 16+ and macOS 13+ with `TelettyClient`:

```swift
import TelettyKit

let client = TelettyClient(baseURL: server, token: token)
let detail = try await client.terminal(id, styled: true, history: true)
```

### Use from another project

Add teletty as a submodule and refer to it by path so an edit in teletty shows up at once in all three toolchains. The manifests below are assumed to be one directory below the project root:

```sh
git submodule add https://github.com/FanBB2333/teletty.git teletty
```

```toml
# pyproject.toml (uv)
[tool.uv.sources]
teletty = { path = "../teletty", editable = true }
```

```jsonc
// package.json (pnpm), and add react and react-dom to Vite's resolve.dedupe
"@teletty/web": "link:../teletty/web"
```

```swift
// Package.swift
.package(path: "../teletty")   // product "TelettyKit"
```

[Papertown's setup](docs/papertown.md) is a complete example, including the values a host passes to keep its own terminal names, messages, and sockets.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## Documentation

- [`docs/python.md`](docs/python.md): Python API, HTTP routes, configuration, and daemon protocol
- [`docs/web.md`](docs/web.md): `@teletty/web` components, hooks, TypeScript types, and fetch client
- [`docs/swift.md`](docs/swift.md): `TelettyKit` SwiftUI views and `TelettyClient`
- [`docs/design.md`](docs/design.md): shared contracts across Python, web, and Swift
- [`docs/papertown.md`](docs/papertown.md): how Papertown sets up teletty as its terminal core

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## Development

The repository contains `src/teletty` (Python core, CLI, HTTP server, and `src/teletty/static` for the built standalone page), `tests/`, `web/` (`@teletty/web` and its standalone app in `web/app/`), `Package.swift` and `swift/` (`TelettyKit`), and `docs/`.

Run the test suites and verify that the shipped page in `src/teletty/static` matches a fresh build:

```sh
uv run --frozen pytest -q
pnpm --dir web typecheck
pnpm --dir web test
pnpm --dir web check:app
swift test
```

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## Contributing

Bug reports, documentation fixes, and patches are welcome.

1. Fork the repository and create a branch.
2. Add or update tests for the changed behavior.
3. Run the Python, web, and Swift checks in [Development](#development).
4. Commit with a [Conventional Commit](https://www.conventionalcommits.org/) message and open a pull request.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## License

Distributed under the MIT License, copyright L1ght. See [LICENSE](LICENSE) for details.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## Acknowledgments

- README structure inspired by [Best-README-Template](https://github.com/othneildrew/Best-README-Template)
- Terminals run in [tmux](https://github.com/tmux/tmux) and [herdr](https://github.com/herdrdev/herdr), alongside the built-in headless PTY daemon
- Extracted from [Papertown](https://github.com/FanBB2333/papertown)

<p align="right">(<a href="#readme-top">back to top</a>)</p>

[license-shield]: https://img.shields.io/github/license/FanBB2333/teletty?style=for-the-badge
[license-url]: LICENSE
[python-shield]: https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white
[python-url]: https://www.python.org/
[react-shield]: https://img.shields.io/badge/React-18-149ECA?style=for-the-badge&logo=react&logoColor=white
[react-url]: https://react.dev/
[swift-shield]: https://img.shields.io/badge/SwiftUI-iOS_16_%2B_macOS_13-F05138?style=for-the-badge&logo=swift&logoColor=white
[swift-url]: https://developer.apple.com/swiftui/
