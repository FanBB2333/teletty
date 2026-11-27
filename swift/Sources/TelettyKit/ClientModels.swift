import Foundation

public struct ServerHealth: Codable, Sendable, Equatable {
    public let ok: Bool
    public let app: String
    public let version: String

    public init(ok: Bool, app: String, version: String) {
        self.ok = ok
        self.app = app
        self.version = version
    }
}

public struct BackendAvailability: Codable, Sendable, Equatable {
    public let ok: Bool
    public let note: String

    public init(ok: Bool, note: String) {
        self.ok = ok
        self.note = note
    }
}

public struct TerminalInfo: Codable, Sendable, Equatable, Identifiable {
    public enum Status: String, Codable, Sendable { case running, exited, failed, unavailable }
    public let id: String
    public let name: String
    public let backend: String
    public let cwd: String
    public let argv: [String]
    public let created: String
    public let status: Status
    public let typing: Bool
    public let attach: String?
    public let error: String?

    public init(id: String, name: String, backend: String, cwd: String, argv: [String], created: String,
                status: Status, typing: Bool, attach: String? = nil, error: String? = nil) {
        self.id = id
        self.name = name
        self.backend = backend
        self.cwd = cwd
        self.argv = argv
        self.created = created
        self.status = status
        self.typing = typing
        self.attach = attach
        self.error = error
    }
}

public struct OpenTerminalOptions: Codable, Sendable, Equatable {
    public var argv: [String]
    public var name: String?
    public var cwd: String?
    public var env: [String: String]?
    public var backend: String?

    public init(argv: [String], name: String? = nil, cwd: String? = nil, env: [String: String]? = nil, backend: String? = nil) {
        self.argv = argv
        self.name = name
        self.cwd = cwd
        self.env = env
        self.backend = backend
    }
}

public struct TerminalDetail: Codable, Sendable, Equatable {
    public let terminal: TerminalInfo
    public let text: String
    public let lines: [[ScreenRun]]?
    public let styles: [ScreenStyle]?
    public let theme: ScreenTheme?
    public let prompt: TermPrompt?

    public init(terminal: TerminalInfo, text: String, lines: [[ScreenRun]]? = nil, styles: [ScreenStyle]? = nil,
                theme: ScreenTheme? = nil, prompt: TermPrompt? = nil) {
        self.terminal = terminal
        self.text = text
        self.lines = lines
        self.styles = styles
        self.theme = theme
        self.prompt = prompt
    }

    public var styled: StyledScreen? {
        guard let lines, let styles, let theme else { return nil }
        return StyledScreen(text: text, lines: lines, styles: styles, theme: theme)
    }
}

public struct Acknowledgement: Codable, Sendable, Equatable {
    public let ok: Bool

    public init(ok: Bool) { self.ok = ok }
}
