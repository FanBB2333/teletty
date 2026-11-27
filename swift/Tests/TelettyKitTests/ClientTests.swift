import Foundation
import TelettyKit
import XCTest

private final class FleetProtocol: URLProtocol {
    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }

    override func startLoading() {
        let url = request.url!
        let parts = URLComponents(url: url, resolvingAgainstBaseURL: false)!
        let info = #"{"id":"fixture","name":"Fixture","backend":"headless","cwd":"/tmp","argv":["sh","-i"],"created":"2026-01-01T00:00:00+00:00","status":"running","typing":true,"attach":null}"#
        var status = 200, response = #"{"ok":true}"#
        XCTAssertEqual(request.value(forHTTPHeaderField: "Accept"), "application/json")
        XCTAssertEqual(request.value(forHTTPHeaderField: "Authorization"), "Bearer test-token")
        let method = request.httpMethod!
        var body: NSDictionary?
        if method == "POST" {
            XCTAssertEqual(request.value(forHTTPHeaderField: "Content-Type"), "application/json")
            if let stream = request.httpBodyStream {
                stream.open()
                defer { stream.close() }
                body = (try? JSONSerialization.jsonObject(with: stream)) as? NSDictionary
            } else if let data = request.httpBody {
                body = (try? JSONSerialization.jsonObject(with: data)) as? NSDictionary
            }
        }
        switch (method, parts.percentEncodedPath) {
        case ("GET", "/mount/api/health"):
            response = #"{"ok":true,"app":"teletty","version":"0.1.0"}"#
        case ("GET", "/mount/api/backends"):
            response = #"{"headless":{"ok":true,"note":""},"tmux":{"ok":false,"note":"unavailable"},"herdr":{"ok":false,"note":"unavailable"}}"#
        case ("GET", "/mount/api/terminals"):
            response = #"{"terminals":[\#(info)]}"#
        case ("POST", "/mount/api/terminals"):
            XCTAssertEqual(body, ["argv": ["sh", "-i"], "name": "Fixture", "cwd": "/tmp",
                                  "env": ["LANG": "C"], "backend": "headless"])
            response = info
        case ("GET", "/mount/api/terminals/t%20%3F%23%2F"):
            XCTAssertEqual(parts.queryItems, [.init(name: "styled", value: "1"), .init(name: "history", value: "1")])
            response = #"{"terminal":\#(info),"prompt":\#(ScreenTests.promptJSON),"# + ScreenTests.screenJSON.dropFirst()
        case ("GET", "/mount/api/terminals/fixture"):
            XCTAssertEqual(parts.queryItems, [.init(name: "styled", value: "0"), .init(name: "history", value: "0")])
            response = #"{"terminal":\#(info),"text":"ready","prompt":null}"#
        case ("GET", "/mount/api/screens"):
            response = #"{"screens":{"fixture":\#(ScreenTests.screenJSON)}}"#
        case ("POST", "/mount/api/terminals/fixture/keys"):
            XCTAssertEqual(body, ["keys": ["esc", "esc", "enter"]])
        case ("POST", "/mount/api/terminals/fixture/type"):
            XCTAssertEqual(body, ["text": "a\nb", "paste": true])
        case ("POST", "/mount/api/terminals/fixture/submit"):
            XCTAssertEqual(body, ["text": "message"])
        case ("POST", "/mount/api/terminals/fixture/prompt"):
            if body?["digest"] as? String == "stale" {
                status = 409
                response = #"{"detail":"The dialog has changed. Read the screen again.","code":"stale_prompt"}"#
            } else {
                XCTAssertEqual(body, ["digest": "1d004155a332115f", "option": 1])
            }
        case ("DELETE", "/mount/api/terminals/fixture"):
            XCTAssertNil(body)
        default:
            XCTFail("Unexpected request \(method) \(parts.percentEncodedPath)")
            status = 404
        }
        let http = HTTPURLResponse(url: url, statusCode: status, httpVersion: nil, headerFields: nil)!
        client?.urlProtocol(self, didReceive: http, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: Data(response.utf8))
        client?.urlProtocolDidFinishLoading(self)
    }

    override func stopLoading() {}
}

final class ClientTests: XCTestCase {
    func testRoutesBodiesModelsAndServerErrors() async throws {
        let config = URLSessionConfiguration.ephemeral
        config.protocolClasses = [FleetProtocol.self]
        let session = URLSession(configuration: config)
        defer { session.invalidateAndCancel() }
        let client = TelettyClient(baseURL: URL(string: "https://fixture.invalid/mount/")!, token: "test-token", session: session)
        let health = try await client.health()
        XCTAssertEqual(health, ServerHealth(ok: true, app: "teletty", version: "0.1.0"))
        let backends = try await client.backends()
        XCTAssertEqual(backends["headless"], BackendAvailability(ok: true, note: ""))
        let openJSON = #"{"argv":["sh","-i"],"name":"Fixture","cwd":"/tmp","env":{"LANG":"C"},"backend":"headless"}"#
        let options = try JSONDecoder().decode(OpenTerminalOptions.self, from: Data(openJSON.utf8))
        XCTAssertEqual(options, OpenTerminalOptions(argv: ["sh", "-i"], name: "Fixture", cwd: "/tmp",
                                                    env: ["LANG": "C"], backend: "headless"))
        let info = try await client.open(options)
        XCTAssertEqual(info, TerminalInfo(id: "fixture", name: "Fixture", backend: "headless", cwd: "/tmp", argv: ["sh", "-i"],
                                          created: "2026-01-01T00:00:00+00:00", status: .running, typing: true))
        let list = try await client.terminals()
        XCTAssertEqual(list, [info])
        let detail = try await client.terminal("t ?#/", styled: true, history: true)
        XCTAssertEqual(detail.terminal, info)
        XCTAssertEqual(detail.prompt?.digest, "1d004155a332115f")
        let wall = try await client.screens()
        XCTAssertEqual(wall.screens[info.id]?.styled, detail.styled)
        let plain = try await client.terminal(info.id)
        XCTAssertNil(plain.styled)
        XCTAssertNil(plain.prompt)
        try await client.keys(info.id, ["esc", "esc", "enter"])
        try await client.type(info.id, "a\nb", paste: true)
        try await client.submit(info.id, "message")
        try await client.answer(info.id, digest: "1d004155a332115f", option: 1)
        do {
            try await client.answer(info.id, digest: "stale", option: 1)
            XCTFail("Expected a stale dialog")
        } catch let e as TelettyHTTPError {
            XCTAssertEqual(e.status, 409)
            XCTAssertEqual(e.code, "stale_prompt")
            XCTAssertEqual(e.detail, "The dialog has changed. Read the screen again.")
        }
        let closed = try await client.close(info.id)
        XCTAssertEqual(closed, Acknowledgement(ok: true))
    }
}
