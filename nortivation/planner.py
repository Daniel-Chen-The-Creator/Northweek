"""Offline calendar scheduling and optional, separate Codex advice for numbered tasks."""

import json
import os
import shutil
import subprocess
import tempfile
import threading
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from .timetable import occurrences

busy = threading.Lock()


def cli_path():
    folders = [os.environ.get("PATH", ""), os.path.expanduser("~/.local/bin")]
    if os.name == "nt":
        if os.environ.get("APPDATA"):
            folders.append(os.path.join(os.environ["APPDATA"], "npm"))
    else:
        folders += ["/opt/homebrew/bin", "/usr/local/bin"]
    return os.pathsep.join(f for f in folders if f)


def available():
    return bool(shutil.which("codex", path=cli_path()))


def data(s, now=None):
    from .insights import active_tasks

    zone = ZoneInfo(s["zone"])
    now = now or datetime.now(zone)
    tasks = sorted(
        (t for t in active_tasks(s, zone) if not t["done"]),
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


def study(s, minutes, send=None):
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
    return dict(plan=(send or ask)(prompt), titles=titles)


def ask(prompt):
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
    env["PATH"] = cli_path()
    cli = shutil.which("codex", path=env["PATH"])
    if not cli:
        raise ValueError("Install Codex")
    with tempfile.TemporaryDirectory() as folder:

        def run(args, stdin="", timeout=12):
            return subprocess.run(
                [cli, *args],
                input=stdin,
                text=True,
                encoding="utf-8",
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
        return result.stdout.strip()


# The weekly calendar works entirely offline, independently of the optional CLI.
def minutes_at(text):
    h, m = text.split(":")
    return int(h) * 60 + int(m)


def hm(n):
    return f"{n // 60:02}:{n % 60:02}"


def monday(day):
    return day - timedelta(days=day.weekday())


def task_weeks(task, zone):
    """Manual goals and bookings count as picks. Sync alone never picks a task."""
    weeks = set()
    if task["source"] == "local":
        for value in (task.get("week"), (task.get("block") or {}).get("day")):
            if value:
                weeks.add(monday(date.fromisoformat(value)).isoformat())
        if task.get("due"):
            day = datetime.fromtimestamp(task["due"], zone).date()
            weeks.add(monday(day).isoformat())
    for week, selected in task.get("weekPicks", {}).items():
        if selected:
            weeks.add(week)
        else:
            weeks.discard(week)
    return sorted(weeks)


def weekly_plan(s, start, limits, now):
    """Pack this week's work into free local time. Never move a manual booking."""
    days = [(start + timedelta(days=i)).isoformat() for i in range(7)]
    today = now.date().isoformat()
    when = now.isoformat(timespec="minutes")[:16]
    first, last = (minutes_at(limits[k]) for k in ("start", "end"))
    booked = {d: [] for d in days}
    used = {d: 0 for d in days}
    slots = []

    def reserve(day, block, *, study=True):
        a, b = minutes_at(block["start"]), minutes_at(block["end"])
        booked[day].append((a, b + (15 if study else 0)))
        if study:
            used[day] += b - a

    # When the clocks change, leave the transition out of the usable window.
    # An interval cannot start in a skipped hour or span two copies of a time.
    for i, day in enumerate(days):
        midnight = datetime.combine(
            start + timedelta(days=i), datetime.min.time(), now.tzinfo
        )
        if midnight.utcoffset() != (midnight + timedelta(days=1)).utcoffset():
            for hour in range(24):
                a = midnight + timedelta(hours=hour)
                b = a + timedelta(hours=1)
                if (
                    a.utcoffset() != b.utcoffset()
                    or a.utcoffset() != a.replace(fold=1).utcoffset()
                ):
                    booked[day].append((max(0, hour * 60 - 1), (hour + 1) * 60))

    if s["term"]:
        for d, item in occurrences(s["term"]):
            if d.isoformat() in booked:
                reserve(d.isoformat(), item, study=False)

    # Never rewrite elapsed blocks, even on a mid-week replan.
    prior = s.get("weekPlans", {}).get(days[0], {})
    for slot in prior.get("slots", []):
        if slot["day"] + "T" + slot["start"] <= when:
            slots.append(slot)
            reserve(slot["day"], slot)

    spent = {}
    for item in s["focus"]["history"]:
        key = item["task"]
        spent[key] = spent.get(key, 0) + item["duration"]
    active = s["focus"]["active"]
    if active and active["since"] is not None:
        key = active["task"]
        elapsed = max(0, int(now.timestamp() * 1000) - active["since"])
        spent[key] = spent.get(key, 0) + elapsed

    pending = []
    for key, task in s["tasks"].items():
        block = task.get("block")
        if block and block["day"] in booked:
            reserve(block["day"], block)
        if task["done"] or days[0] not in task_weeks(task, now.tzinfo):
            continue
        due = datetime.fromtimestamp(task["due"], now.tzinfo) if task["due"] else None
        hours = task.get("estimatedHours")
        if block and not hours:
            continue
        effort = max(1, round((hours or 1) * 60)) - spent.get(key, 0) // 60000
        if block and block["day"] >= today and block["day"] <= days[-1]:
            end = block["day"] + "T" + block["end"]
            if end > when and (
                not due or end <= due.isoformat(timespec="minutes")[:16]
            ):
                a = max(block["day"] + "T" + block["start"], when)
                effort -= minutes_at(block["end"]) - minutes_at(a[-5:])
        for slot in slots:
            if slot["task"] == key and slot["day"] + "T" + slot["end"] > when:
                effort -= minutes_at(slot["end"]) - minutes_at(when[-5:])
        if effort > 0:
            priority = {"High": 0, "Normal": 1, "Low": 2}[
                task.get("priority", "Normal")
            ]
            pending.append((task["due"] or float("inf"), priority, key, effort))

    def earliest(day, cutoff, budget):
        if budget <= 0 or day < today:
            return None
        cursor = first
        if day == today:
            cursor = max(cursor, (now.hour * 60 + now.minute) // 5 * 5 + 5)
        stop = last
        if cutoff:
            limit = cutoff.date().isoformat()
            if day > limit:
                return None
            if day == limit:
                stop = min(stop, cutoff.hour * 60 + cutoff.minute)
        for a, b in sorted(booked[day]) + [(stop, stop)]:
            if cursor >= stop:
                break
            gap = min(a, stop) - cursor
            if gap > 0:
                return cursor, min(gap, budget, 60)
            cursor = max(cursor, b)
        return None

    missing = []
    for deadline, _, key, effort in sorted(pending):
        cutoff = (
            None
            if deadline == float("inf")
            else datetime.fromtimestamp(deadline, now.tzinfo)
        )
        while effort:
            choices = []
            for i, day in enumerate(days):
                cap = limits["daily"][i]
                gap = earliest(day, cutoff, cap - used[day])
                if gap:
                    a, room = gap
                    choices.append(
                        (room < min(15, effort), used[day] / cap, day, a, room)
                    )
            if not choices:
                missing.append({"task": key, "minutes": effort})
                break
            _, _, day, a, room = min(choices)
            length = min(room, effort)
            slot = dict(day=day, start=hm(a), end=hm(a + length), task=key)
            slots.append(slot)
            reserve(day, slot)
            effort -= length
    slots.sort(key=lambda row: (row["day"], row["start"]))
    return dict(
        slots=slots, missing=missing, limits=limits, created=when, zone=s["zone"]
    )
