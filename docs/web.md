# @teletty/web

The package exports React 18 components, hooks, TypeScript types, and a fetch client. Import the stylesheet once in the host app.

```tsx
import { TerminalScreen, createClient, styledOf, useTyper, type TerminalDetail } from '@teletty/web';
import '@teletty/web/styles.css';

const client = createClient(''); // Same origin. Supply a server or mount URL for a remote installation.

function Room({ detail, refresh, showError }: {
  detail: TerminalDetail;
  refresh: () => void;
  showError: (message: string) => void;
}) {
  const { id, typing, status } = detail.terminal;
  const input = useTyper(event => {
    if ('keys' in event) return client.keys(id, event.keys);
    if ('paste' in event) return client.type(id, event.paste, true);
    return client.type(id, event.text);
  }, refresh, showError);

  return <TerminalScreen text={detail.text} screen={styledOf(detail)}
    onInput={typing && status === 'running' ? input : undefined} />;
}
```

Mount the room with `key={detail.terminal.id}` so each terminal owns its input queue and scroll position. Supply the same input function to a key bar to preserve order between typed characters, paste, and button presses.

## Installation

For a host app under `web/` with a `teletty/` submodule at the project root, use `"@teletty/web": "link:../teletty/web"` in the host's dependencies. The package exports TypeScript sources and requires React and React DOM `^18.3.1`. A linked Vite app can set `resolve.dedupe` to `['react', 'react-dom']` and include the host repository root in `server.fs.allow`. The package also exports the teletty logo as `@teletty/web/logo.svg`, for a host that credits teletty.

## Screen and input

| Export | Behavior |
| --- | --- |
| `ScreenRun`, `ScreenStyle`, `ScreenTheme`, `StyledScreen` | A run is a pair of text and a style index. The style can specify foreground, background, bold, italic, underline, and strikethrough. The theme supplies the screen's foreground and background. |
| `ScreenNow`, `ScreensNow` | A successful wall entry has plain text and a styled screen. A failed entry has an `error` string. The wall envelope is `{screens: { [id]: entry }}`. |
| `styledOf(detail)` | Returns the rendering fields when lines, styles, and theme are present, or `null` for a plain read. |
| `StyledLines({screen, labels?})` | Renders runs and newlines. Repeated blank lines collapse to one and trailing blank lines are trimmed. Whitespace with a painted background stays visible. An unknown style index uses the default appearance. |
| `tail(text, lines = 18)` | Returns the last nonblank lines of plain text, joined with newlines. |
| `tailOf(screen, keep = 40)` | Drops trailing blank rows, then slices the last raw rows for the wall. Pass the result to `StyledLines`. |
| `TerminalScreen({text?, screen?, onInput?, labels?, scroll?})` | A focusable `pre.terminal-screen` with a styled or plain view. It follows updates while the reader is within 60 px of the bottom. Supplying `onInput` enables keyboard and paste capture and sets `data-typing`. Input resumes following. Pass `scroll={{ref, onScroll}}` to coordinate the viewport with another tab or a composer. |
| `Typed`, `keyName(event)` | Events are `{text}`, `{paste}`, or `{keys}`. The helper maps named DOM keys and Ctrl+C/D/O/T. The screen leaves Command shortcuts and composing key events to the browser. |
| `useTyper(send, settled?, fail?)` | Returns an enqueue function. One request runs at a time. Adjacent waiting text merges, paste and keys keep their positions. A failed send discards the pending queue and calls `fail(message)`. The settled callback runs after a 150 ms redraw delay. |
| `KEYS`, `KeyName` | The ordered list and union of all 23 public wire names. Labels on buttons can differ from these names. |

## Wall and dialogs

`useScreens(read, intervalMs = 2500)` accepts a function returning a promise of `ScreensNow`. It returns `{screens, unread, error, refresh}`. The first read starts on mount. Each later read waits for the previous one to settle and for the interval to elapse. Hidden documents skip reads. A failure keeps the last good wall, and unmounting stops polling. Call `refresh()` to request an immediate read. A `null` interval pauses polling and retains the last snapshot. Restoring the interval starts a fresh read.

```tsx
import { ScreenWall, useScreens, type TerminalInfo } from '@teletty/web';

function Wall({ items, open }: { items: TerminalInfo[]; open: (id: string) => void }) {
  const { screens, unread } = useScreens(client.screens);
  return <ScreenWall items={items} screens={screens} unread={unread}
    onSelect={t => open(t.id)}
    renderHeader={t => <div className="tw-who"><b>{t.name}</b><span>{t.backend}</span></div>}
    renderFooter={t => <span>{t.cwd}</span>} />;
}
```

Items need an `id` and may have a `name`. Pass `null` for a loading list and `[]` for an empty one. Pass `empty` for a custom empty state. When the host owns the surrounding `div.tw-body`, pass `container={false}` to render its contents directly. The default header shows the name or ID. Use `renderHeader` and `renderFooter` for application metadata, `href(item)` for native links, and `onSelect(item)` for local selection. With both callbacks, modified clicks use the link. An optional `bucket(item)` sets the tile's `data-b` for host styling.

`TermPrompt` contains the digest, title, body lines, options, and hint. Each `TermOption` has a zero-based index, display label, current flag, and optional digit represented as a string or null. Use `PromptDialog` with `id`, `prompt`, `onAnswer(digest, option)`, and `onClose`. It opens a native modal, accepts number shortcuts, serializes answers, and shows a rejected answer inline. The optional `children` slot adds application controls.

To keep custom dialog chrome, mount a component keyed by terminal ID and prompt digest. Inside it, call `usePrompt({id, choices, onClose, labels?})`. Each `PromptChoice` supplies `label`, `pick()`, and an optional `tone`. The hook returns `{busy, error, run, close}`. Call `run(i)` with a zero-based **display position** and let that choice's `pick` send the option's actual index. A busy value of `-1` means ready. Both dismissal and a successful answer record the ID for `promptDismissed(id)`. Use a terminal-scoped digest such as `terminalId + ':' + prompt.digest` when deciding whether to auto-open. `paragraphs(lines)` rejoins a sentence wrapped across terminal rows.

## HTTP client

`createClient(baseUrl, token?)` takes the URL **before** `/api`. A supplied token goes in the Authorization bearer header. All methods return promises. HTTP failures throw `TelettyHTTPError` with `status`, `message`, and the server's `code` when available.

| Method | Result |
| --- | --- |
| `health()`, `backends()` | Server identity and version, or backend availability and notes |
| `terminals()`, `open({argv, name?, cwd?, env?, backend?})` | A `{terminals}` envelope, or the new `TerminalInfo` |
| `terminal(id, {styled?, history?} = {})` | `TerminalDetail` with info, text, nullable prompt, and optional rendering fields. Both flags default to false. |
| `screens()` | `ScreensNow` with one independent entry per terminal |
| `keys(id, keys)`, `type(id, text, paste = false)` | An acknowledgement for named keys or literal input |
| `submit(id, text)`, `answer(id, digest, option)`, `close(id)` | An acknowledgement for submission with Enter, a checked dialog answer, or closing the terminal |

The public keys endpoint accepts 1–32 names. Literal typing accepts 1–20,000 characters. A stale dialog returns HTTP 409. Refresh its screen to obtain the new digest.

## Styling and localisation

The components accept a partial `labels` object. Unspecified entries come from `englishLabels`. The keys are `loading`, `empty`, `screen`, `typeHint`, `reading`, `unread`, `noTerminals`, `open`, `openTerminal`, `choices`, `promptTitle`, `dismiss`, and the formatters `shortcut(number)` and `error(error)`. Terminal output, names, and prompt content come from the server.

```tsx
<TerminalScreen screen={styledOf(detail)} labels={{ screen: 'Session output', empty: 'Waiting for output…' }} />
```

Style the wall through `.tw-body`, `.tw-grid`, `.tw-tile`, `.tw-who`, `.tw-screen`, `.tw-lines`, `.tw-wait`, and `.tw-blank`. The full screen uses `.terminal-screen` with an optional `[data-typing]` marker. The generic stylesheet reads `--ink`, `--panel`, `--panel2`, `--muted`, `--line`, `--brand`, `--font`, `--head`, `--mono`, `--out`, and `--spring` from the host, with neutral fallbacks. A styled screen draws its own theme. The default dialog uses native elements that the host can style or replace with its own view.

## Standalone app

`pnpm --dir web check:app` builds in a temporary directory and compares every asset with `src/teletty/static/`.

From the repository root, run `pnpm --dir web install`, `pnpm --dir web typecheck`, and `pnpm --dir web build:app`. The build replaces `src/teletty/static/`. The server serves these assets at its root. For Vite development, set `TELETTY_DEV_API` to a running teletty server's origin and run `pnpm --dir web dev:app`. Vite proxies API requests to that server.

The app opens a terminal from an executable and one literal argument per line. Leaving the backend at **Server default** honors the server configuration. Keyboard-capable terminals take direct input. Other running terminals take named keys and submitted messages. The wall and terminal controls use the system light or dark preference.

Open the app with `?token=…` to set a bearer token in the tab's session storage. The app removes that parameter from the address after reading it. Use an empty `?token=` to clear the stored token. The standalone strings, brand, and keycap names are the `labels` prop of `App`, with defaults in `web/app/labels.ts`.
