"""CLI entry point for the mail controller."""

from __future__ import annotations

import argparse
import time

from mail_controller.config import load_config
from mail_controller.service import build_service


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mail-controller")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("poll-once")
    serve_parser = subparsers.add_parser("serve")
    serve_parser.add_argument(
        "--interval-seconds",
        type=int,
        default=None,
    )
    subparsers.add_parser("recover")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "poll-once":
        return poll_once_command()
    if args.command == "serve":
        if args.interval_seconds is not None:
            interval_seconds = args.interval_seconds
        else:
            interval_seconds = load_config().poll_interval_seconds
        return serve_command(interval_seconds)
    if args.command == "recover":
        return run_recover()
    return 2


def poll_once_command() -> int:
    config = load_config()
    service = build_service(config)
    service.poll_once()
    service.drain_running_executions()
    return 0


def serve_command(interval_seconds: int) -> int:
    config = load_config()
    service = build_service(config)
    while True:
        service.poll_once()
        service.drain_running_executions()
        time.sleep(interval_seconds)


def run_recover() -> int:
    config = load_config()
    service = build_service(config)
    service.controller.handle({"cmd": "recover"})
    service.drain_running_executions()
    return 0
