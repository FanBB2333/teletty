import SwiftUI
@testable import TelettyKit
import XCTest

final class ScreenTests: XCTestCase {
    @MainActor
    func testHostCanFollowTextAndLocalizeEveryKey() throws {
        let styled = try JSONDecoder().decode(StyledScreen.self, from: Data(Self.screenJSON.utf8))
        let view = TerminalScreenView(text: "same", styled: styled, followStyleChanges: false)
        XCTAssertEqual(view.scrollText, "same")
        XCTAssertNil(view.scrollStyle)
        XCTAssertEqual(TerminalScreenView(styled: styled).scrollStyle, styled)
        XCTAssertEqual(TerminalKeyGrid.keyIDs, ["esc", "tab", "up", "down", "left", "right", "backspace", "enter",
            "ctrl+c", "ctrl+d", "shift+tab", "esc2", "ctrl+o", "ctrl+t", "pageup", "pagedown",
            "1", "2", "3", "4", "y", "n", "space", "/"])
    }

    // Output of the ANSI and bordered-question fixtures in the server tests.
    static let screenJSON = #"""
    {"text":"red plain ok","lines":[[["red",1],[" plain ",0],["ok",2]]],
     "styles":[{},{"fg":"#cd3131"},{"fg":"#14ce14","b":true}],"theme":{"fg":"#24292f","bg":"#ffffff"}}
    """#
    static let promptJSON = #"""
    {"digest":"1d004155a332115f","title":"Question?","body":["Question?"],
     "options":[{"index":0,"label":"Yes","current":true,"key":null},
                {"index":1,"label":"No","current":false,"key":null}],"hint":"Enter to confirm"}
    """#

    func testScreenAndWallWireShapes() throws {
        let decoder = JSONDecoder()
        let styled = try decoder.decode(StyledScreen.self, from: Data(Self.screenJSON.utf8))
        XCTAssertEqual(styled.text, "red plain ok")
        XCTAssertEqual(styled.lines, [[.init(text: "red", style: 1), .init(text: " plain ", style: 0), .init(text: "ok", style: 2)]])
        XCTAssertEqual(styled.styles, [.init(), .init(fg: "#cd3131"), .init(fg: "#14ce14", b: true)])
        XCTAssertEqual(styled.theme, ScreenTheme(fg: "#24292f", bg: "#ffffff"))
        let encoded = try JSONEncoder().encode(styled.lines[0][0])
        XCTAssertEqual(String(decoding: encoded, as: UTF8.self), #"["red",1]"#)

        let wall = #"{"screens":{"a":\#(Self.screenJSON),"b":{"error":"unavailable"}}}"#
        let screens = try decoder.decode(ScreensNow.self, from: Data(wall.utf8)).screens
        XCTAssertEqual(screens["a"]?.styled, styled)
        XCTAssertEqual(screens["b"], ScreenNow(error: "unavailable"))
        XCTAssertNil(screens["b"]?.styled)
    }

    func testPromptWireShape() throws {
        let decoder = JSONDecoder()
        let prompt = try decoder.decode(TermPrompt.self, from: Data(Self.promptJSON.utf8))
        XCTAssertEqual(prompt, TermPrompt(digest: "1d004155a332115f", title: "Question?", body: ["Question?"],
                                         options: [.init(index: 0, label: "Yes", current: true),
                                                   .init(index: 1, label: "No", current: false)], hint: "Enter to confirm"))
        let numbered = #"{"index":0,"label":"Review hooks","current":true,"key":"1"}"#
        let option = try decoder.decode(TermOption.self, from: Data(numbered.utf8))
        XCTAssertEqual(option.key, "1")
        XCTAssertEqual(option.id, 0)
    }

    func testRunAttributesTabsAndUnknownStyles() throws {
        let styleJSON = ##"{"fg":"#010203","bg":"#234567","b":true,"i":true,"u":true,"s":true}"##
        let style = try JSONDecoder().decode(ScreenStyle.self, from: Data(styleJSON.utf8))
        let styled = StyledScreen(lines: [], styles: [.init(), style], theme: .init(fg: "#000000", bg: "#ffffff"))
        let runs = [ScreenRun(text: "a\tb", style: 1), .init(text: "-", style: -1), .init(text: "+", style: 2)]
        let line = ScreenText.line(runs, styled, size: 11)
        XCTAssertEqual(String(line.characters), "a    b-+")
        let first = try XCTUnwrap(line.runs.first)
        XCTAssertEqual(first.foregroundColor, Color(red: 1.0/255, green: 2.0/255, blue: 3.0/255))
        XCTAssertEqual(first.backgroundColor, ScreenText.color("#234567"))
        XCTAssertEqual(first.font, Font.system(size: 11, weight: .bold, design: .monospaced).italic())
        XCTAssertEqual(first.underlineStyle, .single)
        XCTAssertEqual(first.strikethroughStyle, .single)
        let last = try XCTUnwrap(line.runs.last)
        XCTAssertEqual(last.font, Font.system(size: 11, weight: .regular, design: .monospaced))
        XCTAssertNil(last.foregroundColor)
        XCTAssertNil(last.backgroundColor)
        XCTAssertNil(last.underlineStyle)
    }

    func testDisplayedLinesAndPreviewTail() {
        let painted = [ScreenRun(text: "    ", style: 1)]
        let a = [ScreenRun(text: "a", style: 0)], b = [ScreenRun(text: "b", style: 0)]
        let invalid = [ScreenRun(text: "\t", style: -1)], missing = [ScreenRun(text: " ", style: 9)]
        let styled = StyledScreen(lines: [[], a, invalid, missing, b, [], painted, missing, []],
                                  styles: [.init(), .init(bg: "#303030")], theme: .init(fg: "#000000", bg: "#ffffff"))
        XCTAssertEqual(ScreenText.shownLines(styled), [0, 1, 2, 4, 5, 6])
        XCTAssertEqual(ScreenText.shownLines(["", "a", " ", "\t", "b", "", ""]), [0, 1, 2, 4])
        XCTAssertEqual(ScreenText.shownLines([" ", "\t", ""]), [])
        XCTAssertEqual(ScreenText.tail(styled), [a, missing, b, [], painted])
        XCTAssertEqual(ScreenText.tail(styled, rows: 4), [b, [], painted])
        XCTAssertEqual(ScreenText.tail(styled, rows: 0), [])

        let numbered = (1...30).map { [ScreenRun(text: String($0), style: 0)] }
        let long = StyledScreen(lines: numbered + [[], []], styles: [.init()], theme: styled.theme)
        XCTAssertEqual(ScreenText.tail(long), Array(numbered.suffix(22)))
    }
}
