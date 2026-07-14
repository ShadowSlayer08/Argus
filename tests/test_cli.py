"""CLI wiring — every subcommand parses and is bound to a handler."""
import pytest

from trinetra import cli


_ARGVS = [
    ["init"], ["ingest"], ["enrich"], ["kev"], ["certin"], ["certin", "--file", "p.html"],
    ["seed-demo"], ["brief"], ["serve"],
    ["enrich-llm"], ["judge"], ["judge-events"], ["translate"], ["cluster"], ["ask", "a question"],
    ["ioc"], ["seed-ioc"],
    ["geoip"], ["osint"], ["sources"], ["stats"], ["doctor"], ["digest"], ["alerts"],
    ["refresh"], ["refresh", "--full"], ["schedule"], ["schedule", "--every", "12", "--no-llm"],
    ["export"], ["export", "--format", "pdf"], ["export", "--format", "all"],
    ["prune"], ["note"], ["note", "--add", "hi", "--on", "https://x/1"],
    ["note", "--delete", "1"], ["reset"],
]


@pytest.mark.parametrize("argv", _ARGVS, ids=[a[0] for a in _ARGVS])
def test_subcommand_parses_and_binds_handler(argv):
    ns = cli.build_parser().parse_args(argv)
    assert callable(getattr(ns, "func", None))


def test_unknown_command_rejected():
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["definitely-not-a-command"])
