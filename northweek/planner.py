"""Ask the local Codex CLI to arrange anonymous numbered tasks. Never forward LMS text."""

import json
import os
import shutil
import subprocess
import tempfile
import threading
from datetime import date, datetime
from zoneinfo import ZoneInfo

from .timetable import occurrences

busy = threading.Lock()


def available():
    return bool(shutil.which("codex"))


def data(s):
    zone = ZoneInfo(s["zone"])
    now = datetime.now(zone)
    tasks = sorted(
        (t for t in s["tasks"].values() if not t["done"]),
        key=lambda t: (
            (2, 0)
            if not t["due"]
            else ((1, -t["due"]) if t["due"] < now.timestamp() else (0, t["due"]))
        ),
    )[:20]
    blocks = []
    if s["term"]:
        for day, m in occurrences(s["term"]):
            if 0 <= (day - now.date()).days < 7:
                blocks.append([day.isoformat(), m["start"], m["end"]])
    for t in s["tasks"].values():
        b = t.get("block")
        if (
            b
            and not t["done"]
            and 0 <= (date.fromisoformat(b["day"]) - now.date()).days < 7
        ):
            blocks.append([b["day"], b["start"], b["end"]])
    due = [
        (
            i + 1,
            datetime.fromtimestamp(t["due"], zone).isoformat(timespec="minutes")
            if t["due"]
            else None,
        )
        for i, t in enumerate(tasks)
    ]
    return dict(now=now.isoformat(timespec="minutes"), classes=blocks, deadlines=due), [
        t["title"] for t in tasks
    ]


def study(s, minutes):
    numbers, titles = data(s)
    if not titles:
        raise ValueError("No tasks")
    prompt = (
        """Return a concise seven-day study plan in plain text. Each deadline is [task number, due time].
Use only IDs like #1. No tools or files. Avoid class times and past times. Study between 08:00 and 22:00.
Schedule 25-minute blocks with breaks, before deadlines. Prioritize urgent items, flag overdue and infeasible work.
Maximum 300 words. Daily study minutes limit: """
        + str(minutes)
        + "\n"
        + json.dumps(numbers)
    )
    env = {
        k: os.environ[k]
        for k in (
            "PATH",
            "HOME",
            "USERPROFILE",
            "SystemRoot",
            "APPDATA",
            "LOCALAPPDATA",
            "CODEX_HOME",
            "TMP",
            "TEMP",
            "USER",
            "LANG",
        )
        if k in os.environ
    }
    cli = shutil.which("codex")
    if not cli:
        raise ValueError("Install Codex")
    with tempfile.TemporaryDirectory() as folder:

        def run(args, stdin="", timeout=12):
            return subprocess.run(
                [cli, *args],
                input=stdin,
                text=True,
                cwd=folder,
                env=env,
                capture_output=True,
                timeout=timeout,
                check=True,
            )

        check = run(["login", "status"])
        if "chatgpt" not in (check.stderr + check.stdout).lower():
            raise ValueError("Use ChatGPT login")
        args = [
            "exec",
            "--ignore-user-config",
            "--skip-git-repo-check",
            "--ephemeral",
            "--sandbox",
            "read-only",
            "--disable",
            "shell_tool",
            "--disable",
            "apps",
            "-c",
            'web_search="disabled"',
            "-",
        ]
        result = run(args, prompt, 150)
        if not result.stdout.strip():
            raise ValueError("No plan returned")
        return dict(plan=result.stdout.strip(), titles=titles)
