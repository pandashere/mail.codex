import importlib.metadata

from mail_controller.cli import build_parser, main

SUPPORTED_COMMANDS = ("poll-once", "serve", "recover")


def test_parser_accepts_supported_subcommands():
    parser = build_parser()
    for command in SUPPORTED_COMMANDS:
        namespace = parser.parse_args([command])
        assert namespace.command == command


def test_main_handles_supported_subcommands():
    for command in SUPPORTED_COMMANDS:
        assert main([command]) == 0


def test_console_script_entry_point_registered():
    scripts = importlib.metadata.entry_points(group="console_scripts")
    entry = next((entry for entry in scripts if entry.name == "mail-controller"), None)
    assert entry is not None, "mail-controller console script entry point is missing"
    assert entry.value == "mail_controller.cli:main"
