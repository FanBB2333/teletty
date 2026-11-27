import Combine
import Foundation

@MainActor
public final class ScreenWallPoller: ObservableObject {
    @Published public private(set) var screens: [String: ScreenNow] = [:]
    @Published public private(set) var error: Error?

    public init() {}

    /// Run inside the view's task. Each interval starts after the preceding fetch settles.
    public func run(interval: Duration = .milliseconds(2500), fetch: () async throws -> ScreensNow) async {
        while !Task.isCancelled {
            do {
                let result = try await fetch()
                try Task.checkCancellation()
                screens = result.screens
                error = nil
            } catch is CancellationError {
                return
            } catch {
                guard !Task.isCancelled else { return }
                self.error = error
            }
            do { try await Task.sleep(for: interval) }
            catch { return }
        }
    }
}
