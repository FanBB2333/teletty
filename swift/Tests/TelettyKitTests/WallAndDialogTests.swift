import TelettyKit
import XCTest

final class WallAndDialogTests: XCTestCase {
    @MainActor
    func testWallRetainsLastReadAndIgnoresLateResultAfterCancellation() async {
        let wall = ScreenWallPoller()
        let readingAgain = expectation(description: "reading after an error")
        var resume: CheckedContinuation<Void, Never>?
        var reads = 0
        let first = ScreensNow(screens: ["one": ScreenNow(text: "ready")])
        let task = Task {
            await wall.run(interval: .milliseconds(1)) {
                reads += 1
                switch reads {
                case 1: return first
                case 2: throw URLError(.notConnectedToInternet)
                default:
                    await withCheckedContinuation { resume = $0; readingAgain.fulfill() }
                    return ScreensNow(screens: [:])
                }
            }
        }
        await fulfillment(of: [readingAgain], timeout: 2)
        XCTAssertEqual(wall.screens, first.screens)
        XCTAssertEqual((wall.error as? URLError)?.code, .notConnectedToInternet)
        task.cancel()
        resume?.resume()
        await task.value
        XCTAssertEqual(wall.screens, first.screens)
        XCTAssertEqual(reads, 3)
    }

    @MainActor
    func testDialogUsesOptionIndexAndLabelsAndPreventsDuplicateSubmission() async {
        let state = TerminalDialogState()
        let prompt = TermPrompt(digest: "first", title: "Choose", options: [
            TermOption(index: 4, label: "yes", current: true), TermOption(index: 8, label: "no"),
        ])
        let choices = state.options(for: prompt, label: { $0.uppercased() })
        XCTAssertEqual(choices.map(\.label), ["YES", "NO"])
        XCTAssertEqual(choices.first?.current, true)
        let sending = expectation(description: "answer in flight")
        var resume: CheckedContinuation<Void, Never>?
        let task = Task {
            await state.submit(8, for: prompt) { digest, index in
                XCTAssertEqual(digest, "first")
                XCTAssertEqual(index, 8)
                await withCheckedContinuation { resume = $0; sending.fulfill() }
                throw URLError(.timedOut)
            }
        }
        await fulfillment(of: [sending], timeout: 2)
        XCTAssertEqual(state.submitting, 8)
        await state.submit(4, for: prompt) { _, _ in XCTFail("duplicate answer") }
        resume?.resume()
        await task.value
        XCTAssertNil(state.submitting)
        XCTAssertEqual((state.error as? URLError)?.code, .timedOut)
        await state.submit(0, for: prompt) { _, _ in XCTFail("unknown option index") }
        await state.submit(4, for: prompt) { _, index in XCTAssertEqual(index, 4) }
        XCTAssertNil(state.error)
    }
}
