import Combine

@MainActor
public final class TerminalDialogState: ObservableObject {
    @Published public private(set) var submitting: Int?
    @Published public private(set) var error: Error?

    public init() {}

    public func options(for prompt: TermPrompt, label: (String) -> String = { $0 }) -> [TermOption] {
        prompt.options.map { TermOption(index: $0.index, label: label($0.label), current: $0.current, key: $0.key) }
    }

    /// A rendered choice keeps the digest of the screen that offered it.
    public func submit(_ index: Int, for prompt: TermPrompt, answer: (String, Int) async throws -> Void) async {
        guard submitting == nil, prompt.options.contains(where: { $0.index == index }) else { return }
        submitting = index
        error = nil
        defer { submitting = nil }
        do { try await answer(prompt.digest, index) }
        catch { self.error = error }
    }
}
