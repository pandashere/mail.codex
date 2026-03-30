from mail_controller.cli import build_parser


def test_build_parser_exposes_v1_subcommands():
    parser = build_parser()
    subparsers = next(
        action for action in parser._actions if getattr(action, "dest", None) == "command"
    )
    names = set(subparsers.choices)
    assert {"poll-once", "serve", "recover"} <= names
