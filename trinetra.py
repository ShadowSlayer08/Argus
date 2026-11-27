#!/usr/bin/env python3
"""Deprecated entry point — TRINETRA was renamed to ARGUS.

Use:  python argus.py <command>   (or  python -m argus)
This shim forwards to argus.cli for one release so existing commands / scheduled
tasks keep working; it will be removed. See docs/RENAME_TO_ARGUS.md.
"""
import sys

from argus.cli import main

if __name__ == "__main__":
    print("[deprecated] trinetra.py -> argus.py (the project is now ARGUS); "
          "please update your commands.", file=sys.stderr)
    main()
