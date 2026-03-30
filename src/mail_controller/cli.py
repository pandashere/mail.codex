"""CLI entry point for the mail controller."""

from __future__ import annotations

import argparse


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mail-controller")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("poll-once")
    subparsers.add_parser("serve")
    subparsers.add_parser("recover")
    return parser


def main(argv: list[str] | None = None) -> int:
    build_parser().parse_args(argv)
    return 0
