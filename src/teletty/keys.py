"""The public key vocabulary and the two terminal encodings."""
from .config import DEFAULT_MESSAGES, Messages, TelettyError

TMUX_KEYS = {
    "enter": "Enter", "esc": "Escape", "tab": "Tab", "shift+tab": "BTab",
    "space": "Space", "backspace": "BSpace", "up": "Up", "down": "Down",
    "left": "Left", "right": "Right", "pageup": "PPage", "pagedown": "NPage",
    "ctrl+c": "C-c", "ctrl+d": "C-d", "ctrl+o": "C-o", "ctrl+t": "C-t",
}
PTY_KEYS = {
    "enter": "\r", "esc": "\x1b", "tab": "\t", "shift+tab": "\x1b[Z",
    "space": " ", "backspace": "\x7f", "pageup": "\x1b[5~", "pagedown": "\x1b[6~",
    "ctrl+c": "\x03", "ctrl+d": "\x04", "ctrl+o": "\x0f", "ctrl+t": "\x14",
}
ARROWS = {"up": "A", "down": "B", "right": "C", "left": "D"}
PUBLIC = frozenset(TMUX_KEYS) | frozenset("1234yn/")


def validate(names, messages: Messages = DEFAULT_MESSAGES) -> None:
    if (not isinstance(names, (tuple, list)) or not 1 <= len(names) <= 32
            or any(not isinstance(k, str) or k not in PUBLIC for k in names)):
        raise TelettyError.from_code("bad_keys", messages)


def pty_bytes(key: str, application: bool = False, messages: Messages = DEFAULT_MESSAGES) -> bytes:
    if key in ARROWS:
        return (("\x1bO" if application else "\x1b[") + ARROWS[key]).encode()
    if key in PTY_KEYS:
        return PTY_KEYS[key].encode()
    if len(key) == 1 and key.isprintable():
        return key.encode()
    raise TelettyError.from_code("bad_key", messages, key=key)
