"""A raw-mode, offline interactive program for transport tests."""
import argparse
import codecs
import json
import os
from pathlib import Path
import sys
import termios
import tty

parser = argparse.ArgumentParser()
parser.add_argument("--capture")
parser.add_argument("--startup")
parser.add_argument("--app-arrows", action="store_true")
parser.add_argument("--no-bracket", action="store_true")
parser.add_argument("--record-only", action="store_true")
args = parser.parse_args()


def out(text):
    os.write(1, (text + "\r\n").encode())


before = termios.tcgetattr(0)
capture = open(args.capture, "wb", buffering=0) if args.capture else None
try:
    tty.setraw(0)
    if args.startup:
        names = ("TERM", "COLORTERM", "TMUX", "ITERM_TEST", "TEST_VALUE")
        Path(args.startup).write_text(json.dumps({
            "cwd": os.getcwd(), "env": {k: os.environ.get(k) for k in names},
            "tty": os.isatty(0), "size": list(os.get_terminal_size()),
        }))
    if not args.no_bracket:
        os.write(1, b"\x1b[?2004h")
    if args.app_arrows:
        os.write(1, b"\x1b[?1h")
    out("\x1b]0;fixture\x07\x1b[1;32mready ✓\x1b[0m")
    pending = buffer = ""
    paste = dialog = False
    decoder = codecs.getincrementaldecoder("utf8")("replace")
    while chunk := os.read(0, 65536):
        if capture:
            capture.write(chunk)
        if args.record_only:
            continue
        pending += decoder.decode(chunk)
        while pending:
            if pending.startswith("\x1b[200~"):
                paste, pending = True, pending[6:]
                continue
            if pending.startswith("\x1b[201~"):
                paste, pending = False, pending[6:]
                continue
            if len(pending) > 1 and any(mark.startswith(pending) for mark in ("\x1b[200~", "\x1b[201~")):
                break
            c, pending = pending[0], pending[1:]
            if c == "\x1b" and not paste:
                buffer, dialog = "", False
                out("stopped")
            elif dialog and c in "12":
                out("selected " + c)
                dialog = False
            elif c in "\r\n" and not paste:
                text, buffer = buffer, ""
                if text == "exit":
                    sys.exit(7)
                if text == "dialog":
                    dialog = True
                    out("\x1b[2J\x1b[HChoose?\r\n❯ 1. Red\r\n  2. Blue\r\nEnter to confirm")
                else:
                    out("⏺ reply " + text.replace("\n", "|"))
            else:
                buffer += c
finally:
    if capture:
        capture.close()
    termios.tcsetattr(0, termios.TCSADRAIN, before)
