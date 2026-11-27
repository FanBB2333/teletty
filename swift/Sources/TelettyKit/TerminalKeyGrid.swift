import SwiftUI

public struct TerminalKeyGrid: View {
    private struct Key: Identifiable {
        let id: String
        let cap: String
        let name: String
        let symbol: String?
        var keys: [String] { id == "esc2" ? ["esc", "esc"] : [id] }

        init(_ id: String, _ cap: String, _ name: String? = nil, symbol: String? = nil) {
            self.id = id
            self.cap = cap
            self.name = name ?? cap
            self.symbol = symbol
        }
    }

    private static let rows = [
        [Key("esc", "Esc", "Escape"), Key("tab", "Tab", symbol: "arrow.right.to.line"),
         Key("up", "↑", "Up", symbol: "arrow.up"), Key("down", "↓", "Down", symbol: "arrow.down"),
         Key("left", "←", "Left", symbol: "arrow.left"), Key("right", "→", "Right", symbol: "arrow.right"),
         Key("backspace", "⌫", "Delete", symbol: "delete.left"), Key("enter", "⏎", "Return", symbol: "return")],
        [Key("ctrl+c", "⌃C", "Control-C"), Key("ctrl+d", "⌃D", "Ctrl+D"),
         Key("shift+tab", "⇧Tab", "Shift+Tab", symbol: "arrow.left.to.line"), Key("esc2", "Esc×2", "Esc Twice"),
         Key("ctrl+o", "⌃O", "Ctrl+O"), Key("ctrl+t", "⌃T", "Ctrl+T"),
         Key("pageup", "PgUp", "Page Up"), Key("pagedown", "PgDn", "Page Down")],
        [Key("1", "1"), Key("2", "2"), Key("3", "3"), Key("4", "4"), Key("y", "y"), Key("n", "n"),
         Key("space", "␣", "Space", symbol: "space"), Key("/", "/", "Slash")],
    ]

    public static let keyIDs = rows.flatMap { $0.map(\.id) }

    private let labels: [String: String]
    private let keycaps: [String: String]
    private let enabled: Bool
    private let background: Color
    private let send: ([String]) async -> Void
    @State private var sending = false

    public init(labels: [String: String] = [:], keycaps: [String: String] = [:], enabled: Bool = true,
                background: Color = .secondary.opacity(0.12), send: @escaping ([String]) async -> Void) {
        self.labels = labels
        self.keycaps = keycaps
        self.enabled = enabled
        self.background = background
        self.send = send
    }

    public var body: some View {
        VStack(spacing: 5) {
            ForEach(Array(Self.rows.enumerated()), id: \.offset) { _, row in
                HStack(spacing: 5) {
                    ForEach(row) { key in
                        Button {
                            guard !sending else { return }
                            sending = true
                            Task {
                                await send(key.keys)
                                sending = false
                            }
                        } label: {
                            Group {
                                if let symbol = key.symbol, keycaps[key.id] == nil {
                                    Image(systemName: symbol).font(.system(size: 14, weight: .medium))
                                } else {
                                    let cap = keycaps[key.id] ?? key.cap
                                    Text(cap).font(.system(size: cap.count > 2 ? 12 : 15, weight: .medium))
                                        .lineLimit(1).minimumScaleFactor(0.7)
                                }
                            }
                            .frame(maxWidth: .infinity, minHeight: 32, maxHeight: 32)
                            .background(background, in: RoundedRectangle(cornerRadius: 7))
                            .contentShape(RoundedRectangle(cornerRadius: 7))
                        }
                        .buttonStyle(.plain)
                        .help(labels[key.id] ?? key.name)
                        .accessibilityLabel(labels[key.id] ?? key.name)
                    }
                }
            }
        }
        .padding(.horizontal, 10).padding(.top, 6).padding(.bottom, 4)
        .disabled(sending || !enabled)
        .opacity(sending || !enabled ? 0.5 : 1)
    }
}
