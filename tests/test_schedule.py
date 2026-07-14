"""Scheduler-entry generation (Windows Task Scheduler / cron) — pure string plan."""
from trinetra import schedule


def test_windows_plan():
    p = schedule.plan(every_hours=6, platform="win32", python="py.exe", project_dir=".")
    assert p["windows"] and p["platform"] == "Windows Task Scheduler"
    assert p["wrapper"].endswith(".bat")
    assert "trinetra.py refresh --full" in p["wrapper_content"]
    assert "schtasks /Create" in p["register"] and "/MO 6" in p["register"]
    assert "schtasks /Delete" in p["remove"]


def test_linux_plan_is_cron():
    p = schedule.plan(every_hours=8, platform="linux", python="python3", project_dir=".")
    assert not p["windows"] and p["platform"] == "cron"
    assert p["wrapper"].endswith(".sh")
    assert p["wrapper_content"].startswith("#!/bin/sh")
    assert "*/8 * * *" in p["register"] and "crontab -" in p["register"]


def test_no_llm_drops_full():
    p = schedule.plan(full=False, platform="linux", project_dir=".")
    assert "trinetra.py refresh " in p["wrapper_content"]
    assert "refresh --full" not in p["wrapper_content"]


def test_interval_floored_to_one():
    p = schedule.plan(every_hours=0, platform="win32", project_dir=".")
    assert p["every_hours"] == 1 and "/MO 1" in p["register"]


def test_task_name_flows_through():
    p = schedule.plan(task_name="MyPull", platform="win32", project_dir=".")
    assert "MyPull.bat" == p["wrapper"] and '"MyPull"' in p["register"]


def test_install_refuses_on_non_windows():
    import pytest
    p = schedule.plan(platform="linux", project_dir=".")
    with pytest.raises(RuntimeError):
        schedule.install(p)                    # cron install is manual; must not silently no-op
