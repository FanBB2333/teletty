import SwiftUI

public enum ScreenText {
    public static func color(_ hex: String) -> Color {
        let value = UInt32(hex.dropFirst(), radix: 16) ?? 0
        return Color(red: Double(value >> 16 & 255) / 255, green: Double(value >> 8 & 255) / 255,
                     blue: Double(value & 255) / 255)
    }

    public static func line(_ runs: [ScreenRun], _ styled: StyledScreen, size: Double) -> AttributedString {
        var output = AttributedString()
        for run in runs {
            var part = AttributedString(run.text.replacingOccurrences(of: "\t", with: "    "))
            let style = styled.styles.indices.contains(run.style) ? styled.styles[run.style] : nil
            if let fg = style?.fg { part.foregroundColor = color(fg) }
            if let bg = style?.bg { part.backgroundColor = color(bg) }
            let font = Font.system(size: size, weight: style?.b == true ? .bold : .regular, design: .monospaced)
            part.font = style?.i == true ? font.italic() : font
            if style?.u == true { part.underlineStyle = .single }
            if style?.s == true { part.strikethroughStyle = .single }
            output += part
        }
        return output
    }

    private static func blank(_ runs: [ScreenRun], in screen: StyledScreen) -> Bool {
        runs.allSatisfy { run in
            run.text.trimmingCharacters(in: .whitespaces).isEmpty &&
            (!screen.styles.indices.contains(run.style) || screen.styles[run.style].bg == nil)
        }
    }

    public static func shownLines(_ styled: StyledScreen) -> [Int] {
        shownLines(count: styled.lines.count) { blank(styled.lines[$0], in: styled) }
    }

    public static func shownLines(_ plain: [String]) -> [Int] {
        shownLines(count: plain.count) { plain[$0].trimmingCharacters(in: .whitespaces).isEmpty }
    }

    private static func shownLines(count: Int, isBlank: (Int) -> Bool) -> [Int] {
        var shown: [Int] = []
        var wasBlank = false
        for i in 0..<count {
            let empty = isBlank(i)
            if !empty || !wasBlank { shown.append(i) }
            wasBlank = empty
        }
        if wasBlank { shown.removeLast() }
        return shown
    }

    public static func tail(_ styled: StyledScreen, rows: Int = 22) -> [[ScreenRun]] {
        guard rows > 0 else { return [] }
        var result: [[ScreenRun]] = []
        var gap = false
        for runs in styled.lines.reversed() {
            let empty = blank(runs, in: styled)
            if empty && (result.isEmpty || gap) { continue }
            gap = empty
            result.append(runs)
            if result.count == rows { break }
        }
        if gap { result.removeLast() }
        return result.reversed()
    }
}
