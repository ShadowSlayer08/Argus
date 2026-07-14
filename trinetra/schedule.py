"""Generate an unattended-refresh scheduler entry (Windows Task Scheduler / cron).

TRINETRA has no daemon; scheduling is delegated to the OS. This builds a small
wrapper script (cd into the project, run `trinetra refresh`) plus the exact
Task-Scheduler / cron command to register it on an interval. Pure string
generation — the plan is printed for the user to run; `schedule --install`
registers it on Windows. Config is data; nothing here talks to the network.
"""
from __future__ import annotations

import sys
from pathlib import Path


def plan(*, every_hours: int = 6, task_name: str = "TrinetraRefresh", full: bool = True,
         python: str | None = None, project_dir=None, platform: str | None = None) -> dict:
    """Build the scheduler plan for `trinetra refresh` every N hours.

    platform defaults to sys.platform (pass 'win32' / 'linux' to build either)."""
    platform = platform or sys.platform
    python = python or sys.executable
    project = Path(project_dir or Path.cwd()).resolve()
    every_hours = max(1, int(every_hours))
    refresh = "refresh --full" if full else "refresh"
    windows = platform.startswith("win")

    if windows:
        wrapper = f"{task_name}.bat"
        content = ("@echo off\r\n"
                   f'cd /d "{project}"\r\n'
                   f'"{python}" trinetra.py {refresh} >> "{project}\\{task_name}.log" 2>&1\r\n')
        register = (f'schtasks /Create /TN "{task_name}" /SC HOURLY /MO {every_hours} '
                    f'/TR "\\"{project}\\{wrapper}\\"" /F')
        remove = f'schtasks /Delete /TN "{task_name}" /F'
        note = "Windows Task Scheduler"
    else:
        wrapper = f"{task_name}.sh"
        content = ("#!/bin/sh\n"
                   f'cd "{project}" || exit 1\n'
                   f'"{python}" trinetra.py {refresh} >> "{project}/{task_name}.log" 2>&1\n')
        cron = f"7 */{every_hours} * * *"
        register = (f'( crontab -l 2>/dev/null | grep -v "# {task_name}$"; '
                    f'echo "{cron} \\"{project}/{wrapper}\\"  # {task_name}" ) | crontab -')
        remove = f'crontab -l 2>/dev/null | grep -v "# {task_name}$" | crontab -'
        note = "cron"

    return {"platform": note, "windows": windows, "task_name": task_name,
            "every_hours": every_hours, "wrapper": wrapper, "wrapper_content": content,
            "register": register, "remove": remove, "project": str(project)}


def install(p: dict) -> str:
    """Write the wrapper script + register the task (Windows only). Returns a status line.

    Registering a scheduled task is a persistent system change — this only runs
    when the user explicitly passes `schedule --install`."""
    if not p["windows"]:
        raise RuntimeError("auto-install is Windows-only; on this OS create the wrapper "
                           "and run the cron command shown above.")
    import subprocess
    wp = Path(p["project"]) / p["wrapper"]
    wp.write_text(p["wrapper_content"], encoding="utf-8")
    r = subprocess.run(p["register"], shell=True, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"schtasks failed: {(r.stderr or r.stdout).strip()}")
    return f"registered '{p['task_name']}' (every {p['every_hours']}h) -> {wp}"
