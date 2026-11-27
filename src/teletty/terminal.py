"""Screen reads and keyboard actions on one persistent backend handle."""
from __future__ import annotations

from . import ansi, keys, prompts
from .backends import TerminalBackend
from .config import DEFAULT_MESSAGES, Messages


class Terminal:
    def __init__(self, backend: TerminalBackend, handle: dict, *, messages: Messages | None = None):
        self.backend, self.handle = backend, handle
        self.messages = messages or getattr(backend, "messages", DEFAULT_MESSAGES)

    def screen(self, history: bool = False, styled: bool = False) -> dict:
        if history:
            text = self.backend.screen(self.handle, colours=styled)
        elif styled:
            text = self.backend.preview(self.handle)
        else:
            text = self.backend.glance(self.handle)
        return ansi.render(text) if styled else {"text": text}

    def preview(self) -> dict:
        return self.screen(styled=True)

    def prompt(self) -> dict | None:
        return prompts.parse(self.backend.glance(self.handle))

    def answer(self, digest: str, option: int, *, live: bool | None = None) -> None:
        if live is None:
            live = self.alive()
        prompt = self.prompt() if live else None
        names = prompts.answer(prompt, digest, option, self.messages)
        # A numbered dialog can legitimately send digits outside the public key bar.
        self.backend.keys(self.handle, names)

    def keys(self, names: list[str]) -> None:
        keys.validate(names, self.messages)
        self.backend.keys(self.handle, list(names))

    def type(self, text: str, paste: bool = False) -> None:
        self.backend.type(self.handle, text, paste)

    def submit(self, text: str) -> None:
        self.backend.submit(self.handle, text)

    def state(self) -> dict:
        return self.backend.state(self.handle)

    def alive(self) -> bool:
        return self.backend.alive(self.handle)

    def close(self) -> None:
        self.backend.close(self.handle)

    def attach(self) -> str | None:
        return self.backend.attach(self.handle)
