import Foundation

public struct TelettyHTTPError: LocalizedError, Sendable, Equatable {
    public let status: Int
    public let detail: String
    public let code: String?
    public var errorDescription: String? { detail }

    public init(status: Int, detail: String, code: String? = nil) {
        self.status = status
        self.detail = detail
        self.code = code
    }
}

public struct TelettyClient: Sendable {
    private let baseURL: URL
    private let token: String?
    private let session: URLSession

    /// Supply the server or mount point before /api.
    public init(baseURL: URL, token: String? = nil, session: URLSession = .shared) {
        self.baseURL = baseURL
        self.token = token
        self.session = session
    }

    public func health() async throws -> ServerHealth {
        try await request(["health"])
    }

    public func backends() async throws -> [String: BackendAvailability] {
        try await request(["backends"])
    }

    public func terminals() async throws -> [TerminalInfo] {
        struct List: Decodable { let terminals: [TerminalInfo] }
        let list: List = try await request(["terminals"])
        return list.terminals
    }

    public func open(_ options: OpenTerminalOptions) async throws -> TerminalInfo {
        try await request(["terminals"], method: "POST", body: JSONEncoder().encode(options))
    }

    public func terminal(_ id: String, styled: Bool = false, history: Bool = false) async throws -> TerminalDetail {
        try await request(["terminals", id], query: [
            URLQueryItem(name: "styled", value: styled ? "1" : "0"),
            URLQueryItem(name: "history", value: history ? "1" : "0"),
        ])
    }

    public func screens() async throws -> ScreensNow {
        try await request(["screens"])
    }

    @discardableResult
    public func keys(_ id: String, _ keys: [String]) async throws -> Acknowledgement {
        try await post(id, "keys", ["keys": keys])
    }

    @discardableResult
    public func type(_ id: String, _ text: String, paste: Bool = false) async throws -> Acknowledgement {
        struct Input: Encodable { let text: String; let paste: Bool }
        return try await post(id, "type", Input(text: text, paste: paste))
    }

    @discardableResult
    public func submit(_ id: String, _ text: String) async throws -> Acknowledgement {
        try await post(id, "submit", ["text": text])
    }

    @discardableResult
    public func answer(_ id: String, digest: String, option: Int) async throws -> Acknowledgement {
        struct Answer: Encodable { let digest: String; let option: Int }
        return try await post(id, "prompt", Answer(digest: digest, option: option))
    }

    @discardableResult
    public func close(_ id: String) async throws -> Acknowledgement {
        try await request(["terminals", id], method: "DELETE")
    }

    private func post(_ id: String, _ action: String, _ body: some Encodable) async throws -> Acknowledgement {
        try await request(["terminals", id, action], method: "POST", body: JSONEncoder().encode(body))
    }

    private struct Failure: Decodable { let detail: String; let code: String? }

    private func request<T: Decodable>(_ path: [String], method: String = "GET", query: [URLQueryItem] = [],
                                       body: Data? = nil) async throws -> T {
        let url = path.reduce(baseURL.appending(component: "api", directoryHint: .notDirectory)) {
            $0.appending(component: $1, directoryHint: .notDirectory)
        }
        guard var parts = URLComponents(url: url, resolvingAgainstBaseURL: false) else { throw URLError(.badURL) }
        parts.queryItems = query.isEmpty ? nil : query
        guard let endpoint = parts.url else { throw URLError(.badURL) }
        var request = URLRequest(url: endpoint)
        request.httpMethod = method
        request.httpBody = body
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        if body != nil { request.setValue("application/json", forHTTPHeaderField: "Content-Type") }
        if let token, !token.isEmpty { request.setValue("Bearer " + token, forHTTPHeaderField: "Authorization") }
        let (data, response) = try await session.data(for: request)
        guard let http = response as? HTTPURLResponse else { throw URLError(.badServerResponse) }
        let decoder = JSONDecoder()
        guard (200..<300).contains(http.statusCode) else {
            let failure = try? decoder.decode(Failure.self, from: data)
            throw TelettyHTTPError(status: http.statusCode, detail: failure?.detail ?? HTTPURLResponse.localizedString(forStatusCode: http.statusCode),
                                  code: failure?.code)
        }
        return try decoder.decode(T.self, from: data)
    }
}
