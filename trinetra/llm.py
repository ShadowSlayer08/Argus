"""Compatibility shim — the brain now lives in the standalone `cyberbrain` package.

The model brain was lifted out of TRINETRA so every cyber tool can share it
(`from cyberbrain import cyber`). This module re-exports the same names so the
in-repo `from .llm import LLM, cyber, load_config` call sites keep working
unchanged. New code should import from `cyberbrain` directly.
"""
from cyberbrain.brain import (  # noqa: F401
    LLM,
    CyberBrain,
    cyber,
    brain,
    load_config,
    assert_local,
    LOCAL_HOSTS,
    _DEFAULTS,
    _parse_json,
)
