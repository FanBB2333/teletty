# TelettyKit

Add the package at the repository root to an iOS 16+ or macOS 13+ project. The SwiftPM package identity is `teletty` and the library product and import are `TelettyKit`.

```swift
// In ios/Package.swift, with the teletty/ submodule at the project root
dependencies: [.package(path: "../teletty")]
// In the consuming target's dependencies
.product(name: "TelettyKit", package: "teletty")
```

## Read a terminal

```swift
import Foundation
import TelettyKit

func readScreen(server: URL, token: String?, id: String) async throws -> TerminalDetail {
    let client = TelettyClient(baseURL: server, token: token)
    return try await client.terminal(id, styled: true, history: true)
}
```

The client takes the server or mount URL before `/api` and an optional `URLSession`. Its methods are async and throwing. It adds the bearer token to each API request when supplied.

| Method | Result |
| --- | --- |
| `health()` | `ServerHealth` with ok, app, and version |
| `backends()` | A dictionary of `BackendAvailability` keyed by backend name |
| `terminals()` | An array of `TerminalInfo` with id, name, backend, cwd, argv, created, status, typing, and attach. The created value preserves the server's ISO timestamp. |
| `open(_:)` | Accepts `OpenTerminalOptions(argv:name:cwd:env:backend:)` and returns the new terminal's info. Only argv is required. |
| `terminal(_:styled:history:)` | `TerminalDetail` with terminal info, text, optional styled fields, and an optional prompt. Both flags default to false. |
| `screens()` | `ScreensNow` with one entry per terminal, keyed by ID |
| `keys(_:_:)`, `type(_:_:paste:)` | Named keys, or literal input with optional paste mode and no Enter |
| `submit(_:_:)`, `answer(_:digest:option:)`, `close(_:)` | Submit text with Enter, answer a prompt, or close a terminal |

The input, answer, and close calls return a discardable `Acknowledgement`. `TelettyHTTPError` exposes the HTTP `status`, server `detail`, and optional stable `code` for localisation. Transport and decoding errors propagate to the caller. If an answer returns 409, refresh the visible screen to obtain its current prompt.

## Models and rendering

All wire models have public initialisers and conform to `Codable`, `Sendable`, and `Equatable`. The package decodes terminal detail and wall responses from their flat JSON representation.

| Model | Fields and use |
| --- | --- |
| `ScreenRun` | The unkeyed pair `[text, styleIndex]` decodes to `text` and `style` and encodes back to a pair. |
| `ScreenStyle`, `ScreenTheme` | Optional foreground, background, bold, italic, underline, and strike flags in a style. The theme provides the default foreground and background as hex strings. |
| `StyledScreen` | Lines of runs, a style table, a theme, and optional plain text. |
| `ScreenNow`, `ScreensNow` | A wall entry exposes its `styled` projection or a read error. Other entries stay usable when one read fails. `ScreensNow.screens` holds the dictionary. |
| `TermPrompt`, `TermOption` | The prompt holds a digest, title, body, choices, and hint. A choice carries a zero-based `index`, label, current flag, and optional digit key. Send the displayed prompt's digest and that option's index to `answer`. |

`ScreenText.line(_:_:size:)` yields an attributed, monospaced line including run colours and decorations. Each tab becomes four spaces. Negative and out-of-range indexes use the default font and inherit the screen's colours. `ScreenText.color(_:)` converts the server's `#rrggbb` values to SwiftUI colours.

`ScreenText.shownLines(_:)` accepts a `StyledScreen` or an array of plain lines and returns their displayed indexes. It collapses repeated blanks and trims trailing blanks while retaining whitespace with a painted background. `ScreenText.tail(_:rows:)` takes the last 22 displayed rows by default and trims a blank at the start of that slice. The same operation is available as `ScreenPreview.tail(_:rows:)`.

## Plug in a store

A store can publish the latest terminal detail, provide a send operation, and refresh after input has drained. Give each terminal its own `TerminalTyper`. It serializes requests, merges adjacent waiting text, preserves paste and key boundaries, and discards the pending queue after a send failure. Its published `error` clears on the next successful send. The async `settled` closure runs once per drained batch, including after a failure.

```swift
import SwiftUI
import TelettyKit

struct StoreScreen: View {
    let detail: TerminalDetail
    let labels: ScreenLabels
    let keyLabels: [String: String]
    let send: (TerminalInput) async -> String?
    let refresh: () async -> Void
    @Binding var typing: Bool
    @Binding var wrap: Bool
    @Binding var size: Double
    @Binding var follow: Bool
    @StateObject private var typer = TerminalTyper()

    var body: some View {
        let running = detail.terminal.status == .running
        VStack(spacing: 0) {
            TerminalScreenView(text: detail.text, styled: detail.styled, wrap: wrap, size: size,
                               follow: follow, typing: typing, labels: labels)
            if let error = typer.error { Text(error) }
            TerminalKeyGrid(labels: keyLabels, enabled: running) { keys in
                follow = true
                typer.push(.keys(keys))
            }
        }
        .background {
            if detail.terminal.typing && running {
                TerminalKeyboard(active: $typing) { input in
                    follow = true
                    typer.push(input)
                }
                .frame(width: 1, height: 1).opacity(0.01).allowsHitTesting(false)
            }
        }
        .onAppear {
            typer.send = send
            typer.settled = {
                try? await Task.sleep(nanoseconds: 150_000_000)
                await refresh()
            }
        }
    }
}
```

The host can bind wrap, font size, follow, and keyboard visibility to its own preferences or controls. Key the view by terminal ID when switching sessions. `TerminalScreenView` starts at the bottom and follows updates while `follow` is true. Set `followStyleChanges: false` to follow only changes to the plain text. With wrap disabled the screen also scrolls horizontally.

A store using the HTTP client can implement its send closure as follows.

```swift
func send(_ input: TerminalInput, to id: String, using client: TelettyClient) async -> String? {
    do {
        switch input {
        case .text(let text): try await client.type(id, text)
        case .paste(let text): try await client.type(id, text, paste: true)
        case .keys(let keys): try await client.keys(id, keys)
        }
        return nil
    } catch {
        return error.localizedDescription
    }
}
```

`TerminalKeyboard(active:input:)` provides the UIKit or AppKit responder. Releasing first responder updates the binding. Use `TerminalClipboard.text` on the main actor to implement an explicit paste button. A host can still send named keys or submit a message to a running terminal whose `typing` flag is false.

## Strings, colours, and previews

Pass `ScreenLabels(loading:empty:unread:)` to either screen view. Each string has an English default. The styled screen's theme supplies its colours. `foreground` and `background` customise the plain fallback, and `focusColor` controls the full view's typing outline.

`TerminalKeyGrid(labels:keycaps:enabled:background:send:)` contains the 23 public keys and a double-Escape shortcut. The `labels` dictionary customises accessibility and help text, and `keycaps` customises visible text, including keys normally drawn with SF Symbols. Both dictionaries are keyed by wire name, plus `esc2` for the two-key sequence. `TerminalKeyGrid.keyIDs` lists those identifiers in display order. Its send closure receives the ordered names and can call a store directly or feed the shared typer.

```swift
ScreenPreview(screen: wall.screens[id], rows: 22, labels: labels)
    .frame(height: 180)
```

The preview fits about 80 columns into the tile and bottom-aligns the last displayed lines. The host supplies tile headers, actions and navigation.

Keep a `ScreenWallPoller` in a `@StateObject` and call `await wall.run { try await client.screens() }` inside the view's `.task`. The interval defaults to 2.5 seconds and can be passed as a `Duration`. The poller publishes `screens` on success, retains the last screens on error and exposes the latest `error`. Cancelling the task stops polling and discards late results.

`TerminalDialogState.options(for:label:)` supplies translated options with their original indexes and current marker. Pass the tapped index and displayed prompt to `submit(_:for:answer:)`. The injected async closure receives the digest and index. The state publishes the in-flight option as `submitting` and exposes submission errors for the host's own presentation.

## Build

From the repository root, run `swift build` and `swift test`. Xcode 27.2 names the root package's generated scheme `teletty`. The workspace in `swift/` references that same package and supplies the shared `TelettyKit` build scheme.

```sh
export DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer
cd swift
xcodebuild -scheme TelettyKit -destination 'generic/platform=iOS Simulator' -derivedDataPath .build/xcode build
```

To run the same scheme from the repository root, pass `-workspace swift/TelettyKit.xcworkspace` to `xcodebuild`.
