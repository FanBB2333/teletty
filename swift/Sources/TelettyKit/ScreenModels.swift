import Foundation

public struct TermOption: Codable, Sendable, Hashable, Identifiable {
    public var id: Int { index }
    public let index: Int
    public let label: String
    public let current: Bool?
    public let key: String?

    public init(index: Int, label: String, current: Bool? = nil, key: String? = nil) {
        self.index = index
        self.label = label
        self.current = current
        self.key = key
    }
}

public struct TermPrompt: Codable, Sendable, Equatable {
    public let digest: String
    public let title: String
    public let body: [String]?
    public let options: [TermOption]
    public let hint: String?

    public init(digest: String, title: String, body: [String]? = nil, options: [TermOption], hint: String? = nil) {
        self.digest = digest
        self.title = title
        self.body = body
        self.options = options
        self.hint = hint
    }
}

/// The wire representation is an unkeyed pair, [text, index into styles].
public struct ScreenRun: Codable, Sendable, Equatable {
    public let text: String
    public let style: Int

    public init(text: String, style: Int) {
        self.text = text
        self.style = style
    }

    public init(from decoder: Decoder) throws {
        var pair = try decoder.unkeyedContainer()
        text = try pair.decode(String.self)
        style = try pair.decode(Int.self)
    }

    public func encode(to encoder: Encoder) throws {
        var pair = encoder.unkeyedContainer()
        try pair.encode(text)
        try pair.encode(style)
    }
}

public struct ScreenStyle: Codable, Sendable, Equatable {
    public let fg: String?
    public let bg: String?
    public let b: Bool?
    public let i: Bool?
    public let u: Bool?
    public let s: Bool?

    public init(fg: String? = nil, bg: String? = nil, b: Bool? = nil, i: Bool? = nil, u: Bool? = nil, s: Bool? = nil) {
        self.fg = fg
        self.bg = bg
        self.b = b
        self.i = i
        self.u = u
        self.s = s
    }
}

public struct ScreenTheme: Codable, Sendable, Equatable {
    public let fg: String
    public let bg: String

    public init(fg: String, bg: String) {
        self.fg = fg
        self.bg = bg
    }
}

public struct StyledScreen: Codable, Sendable, Equatable {
    public let text: String?
    public let lines: [[ScreenRun]]
    public let styles: [ScreenStyle]
    public let theme: ScreenTheme

    public init(text: String? = nil, lines: [[ScreenRun]], styles: [ScreenStyle], theme: ScreenTheme) {
        self.text = text
        self.lines = lines
        self.styles = styles
        self.theme = theme
    }
}

/// One entry in the wall. A failed read contains only an error.
public struct ScreenNow: Codable, Sendable, Equatable {
    public let text: String?
    public let lines: [[ScreenRun]]?
    public let styles: [ScreenStyle]?
    public let theme: ScreenTheme?
    public let error: String?

    public init(text: String? = nil, lines: [[ScreenRun]]? = nil, styles: [ScreenStyle]? = nil,
                theme: ScreenTheme? = nil, error: String? = nil) {
        self.text = text
        self.lines = lines
        self.styles = styles
        self.theme = theme
        self.error = error
    }

    public var styled: StyledScreen? {
        guard let lines, let styles, let theme else { return nil }
        return StyledScreen(text: text, lines: lines, styles: styles, theme: theme)
    }
}

public struct ScreensNow: Codable, Sendable, Equatable {
    public let screens: [String: ScreenNow]

    public init(screens: [String: ScreenNow]) { self.screens = screens }
}
