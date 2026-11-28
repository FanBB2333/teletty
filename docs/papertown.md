# Papertown integration

Papertown's Python server, Vite app and Swift package use the Git submodule in `teletty/`. Clone them together with `git clone --recurse-submodules https://github.com/FanBB2333/papertown.git`. In an existing Papertown clone, run `git submodule update --init` from its root to check out the recorded commit.

To change teletty, first run `git switch main` in `teletty/`, since submodules usually start with a detached HEAD. Run teletty's tests, then commit and push there. From the Papertown root, run `git add teletty` and commit the updated pointer. Setting `push.recurseSubmodules=check` in Papertown blocks a push that references an unpushed teletty commit.

## Server

Papertown owns the SQLite employee records, launch specifications and generation checks. It reopens a `Terminal` around the stored backend and handle. Its refresh loop computes employee status, releases held messages and records read receipts. External herdr sessions have their own discovery feed and pane-identity check. Their keys and message endpoints return herdr’s original acknowledgements.

| Setting | Papertown value and purpose |
| --- | --- |
| Headless socket | `<data_dir>/ptyd.sock`. Long paths use the namespace `papertown` so their existing hashed socket name resolves under `$TMPDIR/papertown-<uid>`. |
| Daemon | The active server interpreter runs `-m papertown.ptyd SOCKET --log FILE --term-name Papertown --exit-note '[进程已退出，退出码 {code}]'`. The module also accepts the older invocation with just the socket and log. |
| Terminal identity | XTVERSION replies with `Papertown`. The exit line and launch errors use the same Chinese text that existing screens and translation catalogs expect. |
| tmux | Papertown supplies its executable, configured socket and `<data_dir>/tmux.conf` with extended keys for pi. Teletty operates on existing pi session names and checks `@papertown_id` on managed panes. Temporary paste buffers use `pt-`. |
| herdr | Its socket, enabled flag and startup timeout come from Papertown settings. The workspace, tab, pane and terminal IDs remain part of the stored handle. |
| CLI discovery | Both the original executable path and its resolved target exclude `.app/` and `cmux-cli-shims`. |
| Errors and screens | Papertown supplies a `Messages` catalog for the backend, prompt and daemon errors. Its FastAPI handlers retain the status and detail expected by its clients. For large screen responses it supplies its existing gzip decision to `packed`. |

In `server/`, `uv sync --frozen` installs the editable Python package. `uv run --frozen pytest -q` exercises Papertown's own routes and policies. A release of the server can reconnect to a running old daemon over the same socket.

## Web and native clients

The React app links `@teletty/web` from `teletty/web` in the Papertown repository and uses the host's React instance. It supplies translated labels, its existing room scroll position, wall tile headers and footers, and the Kumo dialog around `usePrompt`. The host's API adapter handles its routes, authentication, demo data and translations. The shared stylesheet supplies screen and wall layout. Papertown supplies its four looks and watch-bucket colours.

PapertownUI imports the local Swift product `TelettyKit`. It binds `TerminalScreenView`, `ScreenPreview`, `TerminalKeyGrid` and `TerminalKeyboard` to its conversation store. Help and accessibility labels come from `AppLanguage`. Wrap, type size and key visibility still use `PTTerminalWrap`, `PTTerminalSize` and `PTTerminalKeys`. Both the macOS and iOS targets build through Papertown's existing `Papertown` scheme.
