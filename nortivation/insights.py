"""Local estimates and deterministic scheduling. Grades and timer history stay local."""

import re
import statistics
from collections import defaultdict
from datetime import datetime, timedelta

from pydantic import Field, model_validator

from . import planner, updates
from .connections import fingerprint
from .timetable import Model, occurrences

DEFAULT_LIMITS = dict(start="08:00", end="22:00", daily=[120] * 7)


class Mark(Model):
    course: str = Field(min_length=1, max_length=100)
    current: float = Field(ge=0, le=100)
    assessed: float = Field(ge=0, le=100)
    expected: float = Field(ge=0, le=100)
    target: float = Field(ge=0, le=100)
    credits: float = Field(gt=0, le=100)


class Marks(Model):
    courses: list[Mark] = Field(default_factory=list, max_length=40)
    goal: float = Field(default=3.5, ge=0, le=4)

    @model_validator(mode="after")
    def unique(self):
        if len({m.course.casefold() for m in self.courses}) != len(self.courses):
            raise ValueError("Enter each course once.")
        return self


def points(mark):
    # Illustrative U of T undergraduate scale, no intermediate rounding up.
    for cut, value in [
        (85, 4),
        (80, 3.7),
        (77, 3.3),
        (73, 3),
        (70, 2.7),
        (67, 2.3),
        (63, 2),
        (60, 1.7),
        (57, 1.3),
        (53, 1),
        (50, 0.7),
    ]:
        if mark >= cut:
            return value
    return 0


def projection(marks):
    total = sum(m.credits for m in marks.courses)
    current = targets = ceiling = 0
    rows = []
    for m in marks.courses:
        bank = m.current * m.assessed
        weight = 100 - m.assessed
        estimate = round((bank + m.expected * weight) / 100, 8)
        need = (m.target * 100 - bank) / weight if weight else None
        maximum = (bank + 100 * weight) / 100
        current += points(estimate) * m.credits
        targets += points(m.target) * m.credits
        ceiling += points(maximum) * m.credits
        atRisk = maximum < m.target or estimate < m.target
        rows.append(
            dict(
                **m.model_dump(),
                forecast=round(estimate, 2),
                need=round(max(0, need), 2) if weight else None,
                risk="Above maximum"
                if maximum < m.target
                else "Below target"
                if atRisk
                else "On track",
                gain=round(weight / 10, 2),
                leverage=round(min(10, 100 - m.expected) * weight * m.credits / 100, 4),
            )
        )

    def avg(value):
        return round(value / total, 3) if total else None

    return dict(
        courses=rows,
        goal=marks.goal,
        projected=avg(current),
        targets=avg(targets),
        maximum=avg(ceiling),
    )


def term_key(s):
    t = s.get("term") or {}
    return fingerprint(str((t.get("start"), t.get("end"), t.get("name"))))


def grades(s):
    return projection(Marks.model_validate(s.get("gradebook", {}).get(term_key(s), {})))


def active_tasks(s, zone):
    term = s.get("term")
    valid = {str(c["id"]) for c in updates.timetable_courses(s)}
    for t in s["tasks"].values():
        if t["source"] == "Canvas" and term and term["meetings"]:
            if not any(t["id"].startswith(f"canvas-{cid}-") for cid in valid):
                continue
            if (
                t["due"]
                and not term["start"]
                <= datetime.fromtimestamp(t["due"], zone).date().isoformat()
                <= term["end"]
            ):
                continue
        yield t


def breakdown(s, now):
    zone = now.tzinfo
    day = now.date()
    start = planner.monday(day)
    sessions = defaultdict(int)
    buckets = [0] * 24
    all_time = defaultdict(int)
    today = week = prev = 0
    intervals = list(s["focus"]["history"])
    a = s["focus"]["active"]
    if a and a["since"] is not None:
        intervals.append(
            dict(a, duration=max(0, int(now.timestamp() * 1000) - a["since"]))
        )

    def ms(d):
        return int(datetime.combine(d, datetime.min.time(), zone).timestamp() * 1000)

    m0, m1, m2, stop = map(
        ms, (start - timedelta(days=7), start, day, day + timedelta(days=1))
    )
    for rec in intervals:
        if not all(k in rec for k in ("since", "duration", "task")):
            continue
        a, b = rec["since"], rec["since"] + rec["duration"]
        all_time[rec["task"]] += rec["duration"]
        prev += max(0, min(m1, b) - max(a, m0))
        here = max(0, min(stop, b) - max(a, m1))
        week += here
        today += max(0, min(stop, b) - max(a, m2))
        if here:
            buckets[datetime.fromtimestamp(a / 1000, zone).hour] += here
            sessions[rec.get("session", rec.get("id"))] += here
    return dict(
        today=today // 60000,
        week=week // 60000,
        previous=prev // 60000,
        peak=buckets.index(max(buckets)) if week else None,
        median=round(statistics.median(sessions.values()) / 60000) if sessions else 0,
    ), all_time


def estimates(s, now):
    metrics, spent = breakdown(s, now)
    courses = defaultdict(list)
    work = list(active_tasks(s, now.tzinfo))
    for t in work:
        n = spent[t["id"]] // 60000
        if t["done"] and 5 <= n <= 24 * 60:
            courses[t["course"]].append(n)
    marks = grades(s)["courses"]
    ranking = {}
    current = now.timestamp()
    for t in work:
        if t["done"]:
            continue
        history = courses[t["course"]]
        exam = re.search(r"\b(midterm|final|exam|test)\b", t["title"], re.I)
        effort = (
            round(t["estimatedHours"] * 60)
            if t.get("estimatedHours")
            else (
                round(statistics.median(history))
                if history
                else (
                    180
                    if exam
                    else 90
                    if re.search(
                        r"\b(project|report|essay|assignment|problem set)\b",
                        t["title"],
                        re.I,
                    )
                    else 45
                )
            )
        )
        left = max(0, effort - spent[t["id"]] // 60000)
        until = (t["due"] - current) / 3600 if t["due"] else None
        course = next(
            (m for m in marks if updates.same_course(t["course"], m["course"])), {}
        )
        risk = course.get("risk") == "Below target"
        score = {"High": 32, "Normal": 14, "Low": 0}[t.get("priority", "Normal")] + (
            15 if exam else 0
        )
        score += min(t.get("weight") or 0, 50) * 0.6
        score += 12 if risk else 0
        if until is not None:
            score += min(90, 300 / max(4, until)) if until >= 0 else -100
        if not left:
            score -= 50
        basis = (
            "Your estimate"
            if t.get("estimatedHours")
            else (f"{len(history)} completed tasks" if history else "Task type")
        )
        ranking[t["id"]] = dict(
            id=t["id"],
            minutes=left,
            estimate=effort,
            basis=basis,
            risk=risk,
            priority=round(score, 1),
            exam=bool(exam),
        )
    return metrics, ranking


def week_plan(s, start, limits, now):
    if not s.get("coachSettings", {}).get("adaptive"):
        return planner.weekly_plan(s, start, limits, now)
    _, ranking = estimates(s, now)
    tasks = {}
    for key, t in s["tasks"].items():
        t = tasks[key] = t.copy()
        item = ranking.get(key)
        if item and not t.get("estimatedHours") and not t.get("block"):
            t["estimatedHours"] = item["estimate"] / 60
        if (
            item
            and t.get("priority", "Normal") == "Normal"
            and (item["risk"] or item["exam"] or (t.get("weight") or 0) >= 20)
        ):
            t["priority"] = "High"
    return planner.weekly_plan(dict(s, tasks=tasks), start, limits, now)


def free_slot(s, now):
    day = now.date().isoformat()
    key = planner.monday(now.date()).isoformat()
    plan = s.get("weekPlans", {}).get(key, {})
    limits = plan.get("limits") or s.get("weekLimits", DEFAULT_LIMITS)
    start = max(
        planner.minutes_at(limits["start"]), (now.hour * 60 + now.minute) // 5 * 5 + 5
    )
    end = planner.minutes_at(limits["end"])
    blocks = (
        [m for d, m in occurrences(s["term"]) if d == now.date()] if s["term"] else []
    )
    study = [
        t["block"]
        for t in s["tasks"].values()
        if (t.get("block") or {}).get("day") == day
    ]
    study.extend(b for b in plan.get("slots", []) if b["day"] == day)
    budget = limits["daily"][now.weekday()]
    busy = [
        (planner.minutes_at(b["start"]), planner.minutes_at(b["end"])) for b in blocks
    ]
    for b in study:
        left, right = planner.minutes_at(b["start"]), planner.minutes_at(b["end"])
        budget -= right - left
        busy.append((left, right + 15))
    if budget < 15:
        return None
    busy.sort()
    for a, b in busy + [(end, end)]:
        available = min(a, end) - start
        if available >= 15:
            return dict(start=planner.hm(start), minutes=min(available, budget, 60))
        start = max(start, b)
    return None


def overview(s, now):
    start = planner.monday(now.date())
    key = start.isoformat()
    metrics, ranked = estimates(s, now)
    selected = [
        t
        for t in active_tasks(s, now.tzinfo)
        if key in planner.task_weeks(t, now.tzinfo)
    ]
    picks = [ranked[t["id"]] for t in selected if not t["done"]]
    picks.sort(key=lambda r: -r["priority"])
    limits = s.get("weekPlans", {}).get(key, {}).get("limits") or s.get(
        "weekLimits", DEFAULT_LIMITS
    )
    plan = week_plan(s, start, limits, now)
    gap = free_slot(s, now)
    candidate = next(
        (p for p in picks if gap and 0 < p["minutes"] <= gap["minutes"]), None
    )
    return dict(
        **metrics,
        weekStart=key,
        picks=picks,
        done=len(selected) - len(picks),
        total=len(selected),
        missing=sum(row["minutes"] for row in plan["missing"]),
        gap=gap,
        quick=(candidate or next((p for p in picks if p["minutes"]), {})).get("id"),
        grades=grades(s),
    )


def retime(s, now):
    """Only refresh an existing current-week plan after a material change or missed block."""
    day = now.date()
    start = planner.monday(day)
    key = start.isoformat()
    prior = s.get("weekPlans", {}).get(key)
    if not prior or s["focus"]["active"]:
        return
    tasks = [
        (
            k,
            t.get("estimatedHours"),
            t.get("priority"),
            t.get("weight"),
            t.get("done"),
            t.get("due"),
            t.get("block"),
            key in planner.task_weeks(t, now.tzinfo),
        )
        for k, t in s["tasks"].items()
    ]
    stamp = now.strftime("%Y-%m-%dT%H:%M")
    elapsed = [
        (b["task"], b["day"], b["end"])
        for b in prior["slots"]
        if b["day"] + "T" + b["end"] <= stamp
    ]
    mark = fingerprint(
        str(
            (
                key,
                day,
                tasks,
                elapsed,
                s["focus"]["version"],
                s["term"],
                s["zone"],
                prior["limits"],
                s.get("coachSettings", {}).get("adaptive"),
                grades(s),
            )
        )
    )
    if s.get("retimeKey") == mark:
        return
    s["retimeKey"] = mark
    revised = week_plan(s, start, prior["limits"], now)
    if revised["slots"] != prior["slots"] or revised["missing"] != prior["missing"]:
        s["weekPlans"][key] = revised
        s["lastRetime"] = stamp


def reports(s, now):
    cfg = s.get("coachSettings", {})
    for mode, kind, begin, end in [
        ("morning", "Morning brief", 7, 13),
        ("evening", "Evening review", 19, 24),
        ("weekly", "Weekly review", 17, 24),
    ]:
        if (
            not cfg.get(mode)
            or not begin <= now.hour < end
            or mode == "weekly"
            and now.weekday() != 6
        ):
            continue
        key = f"report-{mode}-{now.date()}"
        if key in s["sent"]:
            continue
        summary = overview(s, now)
        meetings = (
            sorted(
                (
                    m["start"] + " " + m["code"]
                    for d, m in occurrences(s["term"])
                    if d == now.date()
                )
            )
            if s["term"]
            else []
        )
        titles = [s["tasks"][p["id"]]["title"] for p in summary["picks"][:3]]
        text = [
            f"{summary['done']}/{summary['total']} weekly tasks complete. {summary['week']} min focused this week."
        ]
        if mode == "morning":
            text.insert(
                0,
                "Today · "
                + (", ".join(meetings) if meetings else "No scheduled classes"),
            )
        if mode == "evening":
            text.insert(0, f"{summary['today']} min focused today.")
        if mode == "weekly":
            text.append(f"Previous week · {summary['previous']} min.")
        if titles:
            text.append("Next · " + " / ".join(titles))
        if summary["missing"]:
            text.append(f"{summary['missing']} min still need a slot.")
        ts = int(now.timestamp())
        alert = dict(
            task=key,
            key=key,
            report=mode,
            kind=kind,
            course=now.date().isoformat(),
            title=" ".join(text),
            at=ts,
            read=False,
            due=None,
        )
        s["sent"][key] = ts
        s["alerts"].insert(0, alert)
        del s["alerts"][150:]
        if cfg.get("email") and ("gmail" in s["auth"] or "apple" in s["auth"]):
            s["pending"].append(alert)
