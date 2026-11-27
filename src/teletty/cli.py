"""Local CLI for the fleet, HTTP server, and independent PTY daemon."""
from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import fields
from functools import partial

from . import __version__, ptyd
from .config import APP_NAME, BACKENDS, DEFAULT_MESSAGES, Settings, TelettyError, parse_setting
from .fleet import Fleet


def _parser(messages=DEFAULT_MESSAGES, app_name=APP_NAME):
    common = argparse.ArgumentParser(add_help=False, argument_default=argparse.SUPPRESS)
    common.add_argument("--data-dir", type=partial(parse_setting, "data_dir"))
    common.add_argument("--backend", choices=BACKENDS)
    common.add_argument("--messages", type=partial(parse_setting, "messages"), metavar="JSON")
    parser = argparse.ArgumentParser(prog=app_name, parents=[common], description=messages("cli_description"))
    parser.add_argument("--version", action="version", version=__version__)
    subs = parser.add_subparsers(dest="command", required=True)

    hosts = argparse.ArgumentParser(add_help=False, argument_default=argparse.SUPPRESS)
    for name in ("cols", "rows", "namespace", "daemon", "daemon_args", "term_name", "exit_note",
                 "tmux_executable", "tmux_socket", "tmux_identity_option", "tmux_config", "tmux_buffer_prefix",
                 "shim_exclusions", "herdr_socket", "herdr_timeout", "herdr_ready_timeout"):
        hosts.add_argument("--" + name.replace("_", "-"), type=partial(parse_setting, name))
    hosts.add_argument("--herdr-enabled", action=argparse.BooleanOptionalAction)

    def command(name):
        return subs.add_parser(name, parents=[common, hosts], help=messages(name + "_help"),
                               description=messages(name + "_help"))

    serve = command("serve")
    serve.add_argument("--host", default=argparse.SUPPRESS)
    serve.add_argument("--port", type=partial(parse_setting, "port"), default=argparse.SUPPRESS)
    serve.add_argument("--token", default=argparse.SUPPRESS)
    serve.add_argument("--app-name", default=argparse.SUPPRESS)
    daemon = subs.add_parser("ptyd", parents=[common], help=messages("ptyd_help"))
    ptyd.add_arguments(daemon)
    launch = command("open")
    launch.add_argument("--name")
    launch.add_argument("--cwd")
    launch.add_argument("argv", nargs=argparse.REMAINDER)
    command("ls")
    screen = command("screen")
    screen.add_argument("id")
    screen.add_argument("--styled", action="store_true")
    screen.add_argument("--history", action="store_true")
    keys = command("keys")
    keys.add_argument("id")
    keys.add_argument("names", metavar="name", nargs="+")
    typing = command("type")
    typing.add_argument("id")
    typing.add_argument("text")
    typing.add_argument("--paste", action="store_true")
    send = command("send")
    send.add_argument("id")
    send.add_argument("text")
    command("close").add_argument("id")
    return parser


def _local(fleet, args):
    if args.command == "open":
        argv = args.argv[1:] if args.argv[:1] == ["--"] else args.argv
        print(fleet.open(argv, name=args.name, cwd=args.cwd)["id"])
    elif args.command == "ls":
        print(json.dumps(fleet.list(), ensure_ascii=False))
    elif args.command == "close":
        fleet.close(args.id)
    else:
        terminal = fleet.terminal(args.id)
        if args.command == "screen":
            screen = terminal.screen(args.history, args.styled)
            print(json.dumps(screen, ensure_ascii=False) if args.styled else screen["text"])
        elif args.command == "keys":
            terminal.keys(args.names)
        elif args.command == "type":
            terminal.type(args.text, args.paste)
        elif args.command == "send":
            terminal.submit(args.text)


def main(argv: list[str] | None = None) -> int:
    messages = DEFAULT_MESSAGES
    try:
        # Read presentation settings before parsing, so environment overrides also apply to help.
        if raw := os.environ.get("TELETTY_MESSAGES"):
            messages = parse_setting("messages", raw)
        args = _parser(messages, os.environ.get("TELETTY_APP_NAME", APP_NAME)).parse_args(argv)
        if args.command == "ptyd":
            return ptyd.run(args)
        supplied = vars(args)
        settings = Settings.from_env(**{f.name: supplied[f.name] for f in fields(Settings)
                                        if supplied.get(f.name) is not None})
        messages = settings.messages
        if args.command == "serve":
            try:
                import uvicorn
                from .http import create_app
            except ImportError as exc:
                raise TelettyError.from_code("http_missing", messages) from exc
            uvicorn.run(create_app(settings=settings), host=settings.host, port=settings.port)
        else:
            _local(Fleet.from_settings(settings), args)
        return 0
    except TelettyError as exc:
        print(messages("cli_error", code=exc.code, detail=exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
