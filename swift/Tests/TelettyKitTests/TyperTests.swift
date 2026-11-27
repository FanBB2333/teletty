import TelettyKit
import XCTest

final class TyperTests: XCTestCase {
    @MainActor
    func testQueuedTextMergesWithoutCrossingPasteOrKeys() async {
        let started = expectation(description: "first request")
        let drained = expectation(description: "settled")
        var resume: CheckedContinuation<Void, Never>?
        var sent: [TerminalInput] = []
        let typer = TerminalTyper { input in
            sent.append(input)
            if sent.count == 1 {
                await withCheckedContinuation { resume = $0; started.fulfill() }
            }
            return nil
        } settled: { drained.fulfill() }
        typer.push(.text("a"))
        await fulfillment(of: [started], timeout: 2)
        typer.push(.text("b"))
        typer.push(.text("c"))
        typer.push(.paste("x\ny"))
        typer.push(.text("d"))
        typer.push(.keys(["esc", "enter"]))
        XCTAssertEqual(sent, [.text("a")])
        resume?.resume()
        await fulfillment(of: [drained], timeout: 2)
        XCTAssertEqual(sent, [.text("a"), .text("bc"), .paste("x\ny"), .text("d"), .keys(["esc", "enter"])])
        XCTAssertNil(typer.error)
    }

    @MainActor
    func testFailureClearsPendingInputsAndAnotherBatchCanSucceed() async {
        let failed = expectation(description: "settled after failure")
        let recovered = expectation(description: "settled after recovery")
        var sent: [TerminalInput] = []
        let typer = TerminalTyper { input in
            sent.append(input)
            return sent.count == 1 ? "disconnected" : nil
        } settled: { failed.fulfill() }
        typer.push(.keys(["enter"]))
        typer.push(.text("discard"))
        typer.push(.paste("discard"))
        await fulfillment(of: [failed], timeout: 2)
        XCTAssertEqual(typer.error, "disconnected")
        XCTAssertEqual(sent, [.keys(["enter"])])
        typer.settled = { recovered.fulfill() }
        typer.push(.text("next"))
        await fulfillment(of: [recovered], timeout: 2)
        XCTAssertNil(typer.error)
        XCTAssertEqual(sent, [.keys(["enter"]), .text("next")])
    }
}
