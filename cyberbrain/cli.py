"""cyberbrain CLI — the shared local brain as a standalone tool.

`python -m cyberbrain <cmd>` (or the `cyberbrain` console script). Every sibling
cyber tool already imports the brain; this exposes the SAME configured,
local-only, fail-soft client at the shell so you can drive it without TRINETRA:

    python -m cyberbrain health
    python -m cyberbrain models
    python -m cyberbrain gen "one-line TTP for T1566" --profile fast
    python -m cyberbrain ask "who was targeted?" --file passages.txt
    echo "malware.example.com" | python -m cyberbrain embed -
    python -m cyberbrain similar "credential phishing" --file iocs.txt -k 5

Config is data (INV #1): defaults come from config/llm.yaml; point at a sibling
project's file with --config PATH or the CYBERBRAIN_CONFIG env var. Stays local
(INV #7 — assert_local guards --host) and never crashes: an unreachable brain
prints a clear message and exits non-zero, it does not traceback.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from .brain import LLM, brain, load_config
from .rag import answer
from .vectors import VectorStore, retrieve


# --- input helpers ----------------------------------------------------------

def _read_text(arg: str) -> str:
    """A positional text arg, or all of stdin when it is '-'."""
    return sys.stdin.read() if arg == "-" else arg


def _read_lines(path: str | None) -> list[str]:
    """Non-blank lines from a file (or stdin if '-'); [] if no source given."""
    if not path:
        return []
    raw = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
    return [ln.strip() for ln in raw.splitlines() if ln.strip()]


def _make_brain(args) -> LLM:
    """Build the brain from the shared config + per-invocation overrides.

    Isolated so tests can monkeypatch it with a fake brain (no network)."""
    kw: dict = {}
    if getattr(args, "config", None):
        kw["config"] = load_config(Path(args.config))
    if getattr(args, "host", None):
        kw["host"] = args.host
    if getattr(args, "model", None):
        kw["model"] = args.model
    if getattr(args, "profile", None):
        kw["profile"] = args.profile
    return brain(**kw) if kw else brain()


_UNREACHABLE = "[cyberbrain] no response — is Ollama running locally? (brain fail-soft)"


# --- handlers (return a process exit code) ----------------------------------

def cmd_models(args) -> int:
    b = _make_brain(args)
    ms = b.models()
    if ms is None:
        print(f"[cyberbrain] brain unreachable at {b.host}")
        return 1
    print(f"{len(ms)} model(s) on {b.host}:")
    for m in ms:
        print(f"  {m}")
    return 0


def cmd_health(args) -> int:
    b = _make_brain(args)
    ms = b.models()
    ok = ms is not None
    tail = f" · {len(ms)} installed" if ok else ""
    print(f"brain: {'UP' if ok else 'DOWN'} @ {b.host} · default model {b.model}{tail}")
    return 0 if ok else 1


def cmd_gen(args) -> int:
    b = _make_brain(args)
    out = b.generate(_read_text(args.prompt), system=args.system,
                     task=args.task, as_json=args.json)
    if out is None:
        print(_UNREACHABLE)
        return 1
    print(out)
    return 0


def cmd_ask(args) -> int:
    b = _make_brain(args)
    passages = _read_lines(args.file)
    out = answer(b, args.question, passages, model=args.model)
    if out is None:
        print(_UNREACHABLE)
        return 1
    print(out)
    return 0


def cmd_embed(args) -> int:
    b = _make_brain(args)
    vec = b.embed(_read_text(args.text))
    if not vec:
        print("[cyberbrain] no embedding — embedder unreachable or model not pulled")
        return 1
    print(f"dim={len(vec)}")
    if args.full:
        print(json.dumps(vec))
    else:
        head = ", ".join(f"{x:.4f}" for x in vec[:8])
        print(f"[{head}{', …' if len(vec) > 8 else ''}]")
    return 0


def cmd_similar(args) -> int:
    b = _make_brain(args)
    cands = _read_lines(args.file)
    if not cands:
        print("[cyberbrain] need candidates — pass --file with one item per line")
        return 1
    qv = b.embed(args.query)
    if not qv:
        print("[cyberbrain] no embedding for the query (embedder unreachable?)")
        return 1
    store = VectorStore(sqlite3.connect(":memory:"))
    embedded = 0
    for i, c in enumerate(cands):
        cv = b.embed(c)
        if cv:
            store.add(str(i), cv)
            embedded += 1
    if not embedded:
        print("[cyberbrain] could not embed any candidate")
        return 1
    hits = retrieve(store, qv, k=args.k)
    print(f"top {len(hits)} by cosine to {args.query!r}:")
    for rid, sim in hits:
        print(f"  {sim:.3f}  {cands[int(rid)]}")
    return 0


# --- parser -----------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--config", metavar="PATH", help="llm.yaml to load (else CYBERBRAIN_CONFIG / project default)")
    common.add_argument("--host", help="local Ollama host override (must be loopback)")
    common.add_argument("--model", help="model override for this call")
    common.add_argument("--profile", help="workload profile from config (e.g. fast, reason, vision)")

    p = argparse.ArgumentParser(
        prog="cyberbrain",
        description="The shared local-LLM brain as a standalone tool (local-only, fail-soft).")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("models", parents=[common], help="list installed local models").set_defaults(func=cmd_models)
    sub.add_parser("health", parents=[common], help="is the brain reachable?").set_defaults(func=cmd_health)

    pg = sub.add_parser("gen", parents=[common], help="one raw completion ('-' reads stdin)")
    pg.add_argument("prompt")
    pg.add_argument("--system", help="optional system preamble")
    pg.add_argument("--task", default="default", help="budget/timeout task key (default|judgment|…)")
    pg.add_argument("--json", action="store_true", help="ask the model for JSON")
    pg.set_defaults(func=cmd_gen)

    pa = sub.add_parser("ask", parents=[common],
                        help="grounded, citation-required answer over passages (--file / stdin)")
    pa.add_argument("question")
    pa.add_argument("--file", help="passages, one per line ('-' for stdin); grounded ONLY on these")
    pa.set_defaults(func=cmd_ask)

    pe = sub.add_parser("embed", parents=[common], help="embed text -> vector ('-' reads stdin)")
    pe.add_argument("text")
    pe.add_argument("--full", action="store_true", help="print the whole vector as JSON")
    pe.set_defaults(func=cmd_embed)

    ps = sub.add_parser("similar", parents=[common],
                        help="rank candidate lines by cosine similarity to a query")
    ps.add_argument("query")
    ps.add_argument("--file", required=True, help="candidates, one per line ('-' for stdin)")
    ps.add_argument("-k", type=int, default=8, help="how many to return (default 8)")
    ps.set_defaults(func=cmd_similar)

    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    sys.exit(main())
