import SwiftUI

public struct ScreenLabels: Sendable, Equatable {
    public var loading: String
    public var empty: String
    public var unread: String

    public init(loading: String = "Loading…", empty: String = "No terminal output yet.",
                unread: String = "Could not read the terminal screen.") {
        self.loading = loading
        self.empty = empty
        self.unread = unread
    }
}

public struct TerminalScreenView: View {
    private let text: String?
    private let styled: StyledScreen?
    private let wrap: Bool
    private let size: Double
    private let follow: Bool
    private let typing: Bool
    private let labels: ScreenLabels
    private let foreground: Color
    private let background: Color
    private let focusColor: Color
    private let followStyleChanges: Bool

    public init(text: String? = nil, styled: StyledScreen? = nil, wrap: Bool = true, size: Double = 10,
                follow: Bool = true, typing: Bool = false, labels: ScreenLabels = .init(),
                foreground: Color = Color(white: 0.9), background: Color = Color(red: 0.11, green: 0.11, blue: 0.12),
                focusColor: Color = .accentColor, followStyleChanges: Bool = true) {
        self.text = text
        self.styled = styled
        self.wrap = wrap
        self.size = size
        self.follow = follow
        self.typing = typing
        self.labels = labels
        self.foreground = foreground
        self.background = background
        self.focusColor = focusColor
        self.followStyleChanges = followStyleChanges
    }

    var scrollText: String? { styled == nil || !followStyleChanges ? text : nil }
    var scrollStyle: StyledScreen? { followStyleChanges ? styled : nil }

    public var body: some View {
        let plain = styled == nil ? (text ?? "").components(separatedBy: "\n") : []
        let rows = styled.map(ScreenText.shownLines) ?? ScreenText.shownLines(plain)
        let font = Font.system(size: size, design: .monospaced)
        let ink = styled.map { ScreenText.color($0.theme.fg) } ?? foreground
        let paper = styled.map { ScreenText.color($0.theme.bg) } ?? background
        return ScrollViewReader { proxy in
            ScrollView(wrap ? [.vertical] : [.vertical, .horizontal]) {
                LazyVStack(alignment: .leading, spacing: 0) {
                    if rows.isEmpty {
                        Text(text == nil && styled == nil ? labels.loading : labels.empty)
                            .font(font).foregroundStyle(ink.opacity(0.5))
                    }
                    ForEach(rows, id: \.self) { i in
                        Group {
                            if let styled {
                                let runs = styled.lines[i]
                                Text(runs.isEmpty ? AttributedString(" ") : ScreenText.line(runs, styled, size: size))
                            } else {
                                Text(plain[i].isEmpty ? " " : plain[i].replacingOccurrences(of: "\t", with: "    "))
                            }
                        }
                        .font(font).foregroundStyle(ink)
                        .fixedSize(horizontal: !wrap, vertical: true)
                        .frame(maxWidth: wrap ? .infinity : nil, alignment: .leading)
                    }
                    Color.clear.frame(height: 1).id("end")
                }
                .textSelection(.enabled)
                .padding(10)
            }
            .scrollDismissesKeyboard(.interactively)
            .background(paper, in: RoundedRectangle(cornerRadius: 12))
            .overlay {
                if typing { RoundedRectangle(cornerRadius: 12).stroke(focusColor, lineWidth: 1.5) }
            }
            .padding(.horizontal, 10)
            .onAppear { proxy.scrollTo("end", anchor: .bottom) }
            .onChange(of: scrollText) { _ in
                if follow { proxy.scrollTo("end", anchor: .bottom) }
            }
            .onChange(of: scrollStyle) { _ in
                if follow { proxy.scrollTo("end", anchor: .bottom) }
            }
            .onChange(of: follow) { on in
                if on { withAnimation { proxy.scrollTo("end", anchor: .bottom) } }
            }
        }
    }
}

public struct ScreenPreview: View {
    private let screen: ScreenNow?
    private let rows: Int
    private let labels: ScreenLabels
    private let foreground: Color
    private let background: Color

    public init(screen: ScreenNow?, rows: Int = 22, labels: ScreenLabels = .init(),
                foreground: Color = Color(white: 0.9), background: Color = Color(red: 0.07, green: 0.075, blue: 0.09)) {
        self.screen = screen
        self.rows = rows
        self.labels = labels
        self.foreground = foreground
        self.background = background
    }

    public static func tail(_ styled: StyledScreen, rows: Int = 22) -> [[ScreenRun]] {
        ScreenText.tail(styled, rows: rows)
    }

    public var body: some View {
        let styled = screen?.styled
        let ink = styled.map { ScreenText.color($0.theme.fg) } ?? foreground
        let paper = styled.map { ScreenText.color($0.theme.bg) } ?? background
        GeometryReader { geometry in
            let size = min(9.0, max(6.5, Double(geometry.size.width - 20) / (80 * 0.602)))
            VStack(alignment: .leading, spacing: 0) {
                Spacer(minLength: 0)
                if let styled {
                    let lines = Self.tail(styled, rows: rows)
                    if lines.isEmpty { note(labels.empty, ink, size) }
                    ForEach(Array(lines.enumerated()), id: \.offset) { _, runs in
                        Text(runs.isEmpty ? AttributedString(" ") : ScreenText.line(runs, styled, size: size))
                            .font(.system(size: size, design: .monospaced)).foregroundStyle(ink)
                            .lineLimit(1).fixedSize(horizontal: true, vertical: false)
                    }
                } else {
                    note(screen?.error == nil ? labels.loading : labels.unread, ink, size)
                }
            }
            .padding(10)
            .frame(width: geometry.size.width, height: geometry.size.height, alignment: .bottomLeading)
            .clipped()
        }
        .background(paper)
    }

    private func note(_ text: String, _ ink: Color, _ size: Double) -> some View {
        Text(text).font(.system(size: max(size, 9), design: .monospaced)).foregroundStyle(ink.opacity(0.5))
    }
}
