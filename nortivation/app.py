import os
import secrets
import threading
import time
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, available_timezones

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import Field
from starlette.concurrency import run_in_threadpool

from . import briefs, chatgpt, coach, insights, planner, releases, updates
from . import connections as conn
from .store import ROOT, db, milliseconds, reconcile, reminders, stop_interval
from .timetable import Model, T, Term, export, parse_csv, parse_pdf

DEFAULT_LIMITS = dict(start="08:00", end="22:00", daily=[120] * 7)
sync_lock = threading.Lock()
mail_lock = threading.Lock()
wake = threading.Event()
flows = {}
Provider = Literal["gmail", "canvas"]


def now():
    return int(time.time())


def apply_course_sync(s, rows, source):
    previous = s.get("canvasCourses", [])
    reconcile(s, rows, source, now())
    if {c["id"]: c["code"] for c in previous} != {
        c["id"]: c["code"] for c in s.get("canvasCourses", [])
    }:
        updates.reset(s)


def sync(force_updates=False):
    if not sync_lock.acquire(False):
        return
    try:
        with db() as s:
            source = conn.source_id(s)
            zone = s["zone"]
            current_auth = s["auth"].get("canvas", {}).copy()
            feed = s.get("calendarUrl") or conn.FEED
        if not source:
            return
        try:
            rows = conn.pull(source, zone, feed)
            with db() as s:
                if conn.source_id(s) == source:
                    apply_course_sync(s, rows, source)
                    if updates.enabled(s):
                        updates.request(force_updates)
        except Exception as exc:
            status = (
                exc.response.status_code
                if isinstance(exc, httpx.HTTPStatusError)
                else None
            )
            with db() as s:
                if conn.source_id(s) != source:
                    return
                if current_auth.get("developer"):
                    auth = s["auth"].get("canvas")
                    if auth != current_auth:
                        return
                    if status == 401:
                        auth["rejected"] = True
                        reminders(s)
                        s["error"] = (
                            "Quercus rejected this credential. Replace it in Settings. Saved tasks kept."
                        )
                        return
                    if isinstance(exc, conn.DevelopmentPaused):
                        s["error"] = (
                            "Quercus sync paused. Check Settings. Saved tasks kept."
                        )
                        return
                s["error"] = (
                    "Sync failed. Previous tasks kept. "
                    + (f"HTTP {status}. " if status else "")
                    + "Check your connection or reconnect in Settings."
                )
    finally:
        sync_lock.release()


def send_pending():
    with mail_lock:
        with db() as s:
            reminders(s)
            rows = s["pending"][:40]
            apple = s["auth"].get("apple")
            zone = s["zone"]
        if not rows:
            with db() as s:
                s["mailError"] = ""
            return
        try:
            conn.mail(rows, zone, apple)
        except Exception:
            with db() as s:
                s["mailError"] = (
                    "Check Mail and macOS Automation permission. Retrying email alerts."
                    if apple
                    else "Gmail delivery failed. Retrying. Check the Gmail API and reconnect if needed."
                )
        else:
            with db() as s:
                s["pending"] = [a for a in s["pending"] if a not in rows]
                s["mailError"] = ""


def worker(stop):
    next_sync = next_mail = failures = 0
    while not stop.is_set():
        try:
            if now() >= next_sync:
                sync()
                with db() as s:
                    failures = min(5, failures + 1) if s["error"] else 0
                    next_sync = now() + conn.POLL * (2**failures)
            with db() as s:
                reminders(s)
            if now() >= next_mail:
                send_pending()
                with db() as s:
                    next_mail = now() + (120 if s["mailError"] else 10)
        except Exception:
            print(
                "Background check failed. Check local database permissions.", flush=True
            )
        if wake.wait(10):
            next_sync = 0
        wake.clear()


@asynccontextmanager
async def lifespan(app):
    with db() as s:
        if s["auth"].get("canvas", {}).get("host", conn.CANVAS) != conn.CANVAS:
            s["auth"].pop("canvas", None)
        if s.get("calendarUrl") and not s["calendarUrl"].startswith(conn.CANVAS + "/"):
            s.pop("calendarUrl")
        if s["baseline"] and conn.source_id(s) != s["baseline"]:
            clear_remote(s)
    stop = threading.Event()
    job = threading.Thread(target=worker, args=(stop,), daemon=True)
    scanner = threading.Thread(target=updates.worker, args=(stop,), daemon=True)
    companion = threading.Thread(target=coach.worker, args=(stop,), daemon=True)
    companion.start()
    scanner.start()
    job.start()
    yield
    stop.set()
    wake.set()
    updates.request()
    job.join(timeout=2)
    scanner.join(timeout=2)
    companion.join(timeout=2)


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def local_only(request: Request, call_next):
    h = request.headers
    if h.get("host") != "127.0.0.1:8765":
        return Response(status_code=403)
    if request.url.path.startswith("/api/"):
        if h.get("x-nortivation") != "1" or h.get("origin", conn.ORIGIN) != conn.ORIGIN:
            return Response(status_code=403)
    if request.method == "POST":
        if releases.public()["status"] in ("downloading", "installing"):
            return JSONResponse(
                {"detail": "An update is in progress. Wait for restart."},
                status_code=409,
            )
        length = h.get("content-length", "")
        if not length.isdigit() or int(length) > 6_000_000 or "transfer-encoding" in h:
            return Response(status_code=413)
    res = await call_next(request)
    res.headers.update(
        {
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
        }
    )
    return res


@app.get("/api/state")
def state():
    with db() as s:
        zone = ZoneInfo(s["zone"])
        public = {
            k: s[k]
            for k in (
                "term",
                "tasks",
                "zone",
                "alerts",
                "lastSync",
                "error",
                "mailError",
                "revision",
                "focus",
            )
        }
        return dict(
            **public,
            taskWeeks={k: planner.task_weeks(t, zone) for k, t in s["tasks"].items()},
            courses=course_options(s),
            weekPlans=s.get("weekPlans", {}),
            weekLimits=s.get("weekLimits", DEFAULT_LIMITS),
            termDates=s.get("termDates", []),
            gmail=s["auth"].get("gmail", {}).get("email"),
            appleMail=s["auth"].get("apple", {}).get("email"),
            canApple=conn.apple_available(),
            localGoogle=bool(
                s.get("googleClient") and not os.getenv("GOOGLE_CLIENT_ID")
            ),
            canvas="canvas" in s["auth"],
            developer=developer_state(s),
            courseUpdates=updates.public(s),
            software=releases.public(),
            syncedCourses=len(s.get("canvasCourses", [])),
            feed=bool(conn.FEED or s.get("calendarUrl")),
            customFeed=bool(s.get("calendarUrl")),
            canvasHost=conn.CANVAS,
            canCanvas=conn.enabled("canvas"),
            canGmail=all(conn.config("gmail", s).values()),
            identity=s.get("identity"),
            poll=conn.POLL,
            codex=planner.available(),
            ai=chatgpt.status(s),
            coach=coach.snapshot(s),
            syncing=sync_lock.locked(),
        )


@app.post("/api/preview/{kind}")
async def preview(request: Request, kind: Literal["pdf", "csv"]):
    raw = await request.body()
    try:
        if kind == "pdf" and not raw.startswith(b"%PDF-"):
            raise ValueError()
        return await run_in_threadpool(parse_pdf if kind == "pdf" else parse_csv, raw)
    except Exception:
        raise HTTPException(
            422,
            "Could not read this file. Use a text-based ACORN weekly PDF or the CSV template. Import one term at a time.",
        ) from None


@app.get("/template.csv")
def template():
    return Response(
        (ROOT / "examples/timetable.csv").read_bytes(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=timetable.csv"},
    )


@app.post("/api/term")
def term(data: Term):
    with db() as s:
        # Keep only the previous dates for historical week numbers. The active
        # timetable remains the sole source of recurring classes.
        periods = s.setdefault("termDates", [])
        if s["term"]:
            periods.append({k: s["term"][k] for k in ("start", "end", "name")})
        s["term"] = data.model_dump(mode="json")
        if s.get("autoScope") and coach.scope(s) != s["autoScope"]:
            chatgpt.stop_auto(s)
        updates.reset(s)
        if updates.enabled(s):
            updates.request(True)
        periods[:] = [
            d
            for d in periods
            if d["end"] < s["term"]["start"] or d["start"] > s["term"]["end"]
        ]
        codes = {m.code.casefold() for m in data.meetings}
        codes.update(c["code"].casefold() for c in s.get("canvasCourses", []))
        s["hiddenCourses"] = [key for key in s.get("hiddenCourses", []) if key in codes]
    return True


@app.get("/api/export")
def ics():
    with db() as s:
        data = export(s)
    return Response(data, media_type="text/calendar")


class Zone(Model):
    zone: str


@app.post("/api/zone")
def change(data: Zone):
    if data.zone not in available_timezones():
        raise HTTPException(422, "Invalid time zone")
    with db() as s:
        if s["zone"] != data.zone:
            s["zone"] = data.zone
            updates.reset(s)
            if updates.enabled(s):
                updates.request(True)
    return True


class FocusChange(Model):
    version: int
    task: str = ""
    week: date | None = None
    record: str = ""
    duration: int = Field(default=0, ge=0, le=3600000000)


@app.post("/api/focus/{action}")
def focus_change(
    action: Literal["start", "pause", "resume", "finish", "edit", "delete"],
    change: FocusChange,
):
    with db() as s:
        clock = s["focus"]
        current = clock["active"]
        if change.version != clock["version"]:
            raise HTTPException(
                409, "Timer changed in another tab. Check the updated timer."
            )
        if action == "start":
            if current:
                raise HTTPException(409, "Finish the current session first.")
            task = s["tasks"].get(change.task)
            if change.task and (not task or task["done"]):
                raise HTTPException(409, "Pick an open task.")
            if (
                task
                and change.week
                and planner.monday(change.week).isoformat()
                not in planner.task_weeks(task, ZoneInfo(s["zone"]))
            ):
                raise HTTPException(
                    409, "This task has left the week. Pick another task."
                )
            clock["active"] = dict(
                session=secrets.token_hex(12),
                task=change.task,
                title=task["title"] if task else "General study",
                since=milliseconds(),
            )
        elif action in ("pause", "resume", "finish"):
            if not current:
                raise HTTPException(409, "No active session.")
            if action == "resume":
                if current["since"] is not None:
                    raise HTTPException(409, "Already running.")
                current["since"] = milliseconds()
            else:
                stop_interval(clock, finish=action == "finish")
                return True
        else:
            item = next((i for i in clock["history"] if i["id"] == change.record), None)
            if not item:
                raise HTTPException(404, "Study interval not found.")
            if action == "delete":
                clock["history"].remove(item)
            else:
                if change.duration == 0:
                    raise HTTPException(422, "Use a positive duration.")
                item["duration"] = change.duration
        clock["version"] += 1
    return True


def course_options(s):
    """Keep manual categories between terms. Hidden courses only affect the picker."""
    meetings = (s.get("term") or {}).get("meetings", [])
    hidden = set(s.get("hiddenCourses", []))
    choices = {}
    for meeting in [*meetings, *s.get("canvasCourses", [])]:
        name = meeting["code"]
        key = name.casefold()
        if key not in hidden:
            choices.setdefault(key, {"name": name, "imported": True})
    for name in s.get("customCourses", []):
        choices.setdefault(name.casefold(), {"name": name, "imported": False})
    return list(choices.values())


class CourseChange(Model):
    name: str = Field(min_length=1, max_length=60)
    previous: str | None = Field(default=None, min_length=1, max_length=60)


@app.post("/api/courses/{action}")
def change_course(action: Literal["add", "rename", "remove"], data: CourseChange):
    name = data.name
    key = name.casefold()
    if not name.isprintable():
        raise HTTPException(422, "Use a single line for the course name.")
    with db() as s:
        visible = {c["name"].casefold(): c for c in course_options(s)}
        custom = s.setdefault("customCourses", [])
        hidden = set(s.get("hiddenCourses", []))
        if action == "remove":
            if key not in visible:
                raise HTTPException(404, "This course was already removed.")
            if visible[key]["imported"]:
                hidden.add(key)
            custom[:] = [n for n in custom if n.casefold() != key]
        else:
            previous = data.previous if action == "rename" else None
            if action == "rename" and (
                previous not in custom
                or visible.get(previous.casefold(), {}).get("imported")
            ):
                raise HTTPException(409, "Only custom courses can be renamed here.")
            if key in visible and (not previous or key != previous.casefold()):
                raise HTTPException(409, "That course is already on your list.")
            imported = next(
                (
                    m["code"]
                    for m in [
                        *(s.get("term") or {}).get("meetings", []),
                        *s.get("canvasCourses", []),
                    ]
                    if m["code"].casefold() == key
                ),
                None,
            )
            if previous:
                if imported:
                    custom.remove(previous)
                else:
                    custom[custom.index(previous)] = name
                for task in s["tasks"].values():
                    if task["source"] == "local" and task["course"] == previous:
                        task["course"] = imported or name
                for alert in s["alerts"] + s["pending"]:
                    if (
                        alert["course"] == previous
                        and s["tasks"].get(alert["task"], {}).get("source") == "local"
                    ):
                        alert["course"] = imported or name
            elif not imported:
                custom.append(name)
            hidden.discard(key)
        s["hiddenCourses"] = sorted(hidden)
        return next(
            (c["name"] for c in course_options(s) if c["name"].casefold() == key), None
        )


class Block(Model):
    day: date
    start: str = Field(pattern=T)
    end: str = Field(pattern=T)


class Effort(Model):
    weight: float | None = Field(default=None, ge=0, le=100, allow_inf_nan=False)
    estimatedHours: float | None = Field(
        default=None, gt=0, le=10000, allow_inf_nan=False
    )
    priority: Literal["Low", "Normal", "High"] = "Normal"


@app.post("/api/effort/{id}")
def local_effort(id: str, data: Effort):
    with db() as s:
        t = s["tasks"].get(id)
        if not t or t["source"] == "local":
            raise HTTPException(404, "Synced task not found")
        t.update(data.model_dump())
    return True


class Task(Effort):
    title: str = Field(min_length=1, max_length=200)
    course: str = Field(default="Personal", max_length=60)
    due: datetime | None = None
    block: Block | None = None
    week: date | None = None


def save(data, id=None):
    with db() as s:
        if id and s["tasks"].get(id, {}).get("source") != "local":
            raise HTTPException(404, "Unknown personal task")
        key = id or secrets.token_hex(12)
        old = s["tasks"].get(key, {})
        due = data.due
        if due:
            zone = ZoneInfo(s["zone"])
            if due.tzinfo is None:
                due = due.replace(tzinfo=zone)
                if datetime.fromtimestamp(due.timestamp(), zone) != due:
                    raise HTTPException(422, "Time skipped by daylight saving")
            if not 1970 < due.year < 2100:
                raise HTTPException(422, "Check the year")
        if data.block:
            block = data.block
            if not 1970 < block.day.year < 2100 or block.start >= block.end:
                raise HTTPException(
                    422, "Choose an end time after the start, on the same day."
                )
            zone = ZoneInfo(s["zone"])
            for value in (block.start, block.end):
                dt = datetime.fromisoformat(f"{block.day}T{value}").replace(tzinfo=zone)
                if datetime.fromtimestamp(dt.timestamp(), zone) != dt:
                    raise HTTPException(422, "Time skipped by daylight saving")
        week = None
        if data.week and not data.block and not due:
            week = (data.week - timedelta(days=data.week.weekday())).isoformat()
        s["tasks"][key] = dict(
            week=week,
            weekPicks=old.get("weekPicks", {}),
            block=data.block.model_dump(mode="json") if data.block else None,
            id=key,
            title=data.title,
            course=data.course or "Personal",
            estimatedHours=data.estimatedHours
            if "estimatedHours" in data.model_fields_set
            else old.get("estimatedHours"),
            weight=data.weight
            if "weight" in data.model_fields_set
            else old.get("weight"),
            priority=data.priority
            if "priority" in data.model_fields_set
            else old.get("priority", "Normal"),
            due=int(due.timestamp()) if due else None,
            source="local",
            url="",
            checked=old.get("checked", False),
            done=old.get("done", False),
            submitted=False,
        )
        reminders(s)
    return True


@app.post("/api/tasks")
def create(data: Task):
    return save(data)


class WeekChoice(Model):
    task: str = Field(min_length=1, max_length=128)
    week: date
    selected: bool


@app.post("/api/week-choice")
def set_week_choice(data: WeekChoice):
    """Change only this week's membership, never submission state or reminders."""
    if not 1970 <= data.week.year <= 2099:
        raise HTTPException(422, "Choose a week between 1970 and 2099.")
    week = planner.monday(data.week).isoformat()
    with db() as s:
        task = s["tasks"].get(data.task)
        if not task:
            raise HTTPException(404, "Task no longer available.")
        if data.selected and task["done"]:
            raise HTTPException(409, "Choose an open task.")
        task.setdefault("weekPicks", {})[week] = data.selected
        plan = s.get("weekPlans", {}).get(week)
        if not data.selected and plan:
            stamp = datetime.fromtimestamp(now(), ZoneInfo(s["zone"])).strftime(
                "%Y-%m-%dT%H:%M"
            )
            plan["slots"] = [
                b
                for b in plan["slots"]
                if b["task"] != data.task or b["day"] + "T" + b["start"] <= stamp
            ]
            plan["missing"] = [b for b in plan["missing"] if b["task"] != data.task]
    return True


@app.post("/api/tasks/{id}")
def edit(data: Task, id: str):
    return save(data, id)


@app.post("/api/tasks/{id}/{action}")
def update(id: str, action: Literal["done", "open", "delete"]):
    with db() as s:
        t = s["tasks"].get(id)
        if not t:
            raise HTTPException(404, "Task missing")
        if action == "delete":
            if t["source"] != "local":
                raise HTTPException(403, "Read-only")
            del s["tasks"][id]
        else:
            t["checked"] = action == "done"
            t["done"] = t["checked"] or t["submitted"]
        reminders(s)
    return True


@app.post("/api/read")
def read():
    with db() as s:
        for a in s["alerts"]:
            a["read"] = True
    return True


def developer_state(s):
    auth = s["auth"].get("canvas", {})
    status = conn.dev_status(auth, now())
    if status is None and not conn.DEV:
        return None
    return dict(
        enabled=conn.DEV,
        keychain=conn.DEV and conn.mac_vault() is not None,
        status=status,
        expires=auth.get("expires") if status else None,
        remember=bool(auth.get("remember")),
    )


def dev_input(obj, zone):
    # Parse this body privately. Pydantic error responses can include rejected input.
    if not isinstance(obj, dict) or set(obj) - {"token", "expires", "remember"}:
        raise ValueError()
    value = obj["token"].strip()
    if (
        not value.isascii()
        or not value.isprintable()
        or " " in value
        or not 10 <= len(value) <= 2048
    ):
        raise ValueError()
    dt = datetime.fromisoformat(obj["expires"])
    if dt.tzinfo or dt.second or dt.microsecond:
        raise ValueError()
    local = dt.replace(tzinfo=zone)
    expires = int(local.timestamp())
    if (
        datetime.fromtimestamp(expires, zone) != local
        or not 0 < expires - now() <= 30 * 86400
    ):
        raise ValueError()
    return value, expires, obj.get("remember") is True


def dev_connect(value, expires, remember):
    if not conn.DEV or conn.CANVAS != conn.QUERCUS:
        raise HTTPException(404, "Unavailable")
    if not sync_lock.acquire(False):
        raise HTTPException(409, "Sync in progress. Try again when it finishes.")
    try:
        with db() as s:
            old = s["auth"].get("canvas", {}).copy()
        if old and not old.get("developer"):
            raise HTTPException(409, "Disconnect Canvas OAuth before testing.")
        try:
            user, rows = conn.verify_developer(value)
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            message = {
                401: "Quercus rejected this credential. Check its expiry.",
                403: "Your account cannot read a requested Quercus resource.",
                429: "Quercus is busy. Wait a few minutes and try again.",
            }.get(status, "Quercus could not complete the check. Try again later.")
            raise HTTPException(400, message) from None
        except Exception:
            raise HTTPException(
                400, "Could not verify Quercus. Prior data kept. Check your connection."
            ) from None
        if old and old["user"] != user:
            raise HTTPException(
                409, "This is another account. Disconnect the previous account first."
            )
        if expires <= now():
            raise HTTPException(422, "The selected expiry has passed.")
        auth = dict(
            developer=True,
            user=user,
            host=conn.QUERCUS,
            expires=expires,
            remember=remember,
            slot=secrets.token_hex(16),
        )
        with mail_lock:
            try:
                with db() as s:
                    if s["auth"].get("canvas", {}) != old:
                        raise HTTPException(409, "Connection changed. Please retry.")
                    if not old:
                        clear_remote(s)
                    s["auth"]["canvas"] = auth
                    s["alerts"] = [
                        a for a in s["alerts"] if a["task"] != "quercus-access"
                    ]
                    s["sent"] = {
                        k: v
                        for k, v in s["sent"].items()
                        if not k.startswith("quercus-access:")
                    }
                    apply_course_sync(s, rows, conn.source_id(s))
                    conn.hold_dev(auth, value)
                    conn.forget_dev(old)
            except HTTPException:
                raise
            except Exception:
                try:
                    conn.forget_dev(auth)
                except Exception:
                    pass
                raise HTTPException(
                    409,
                    "Could not save the connection. Check local storage or unlock Keychain.",
                ) from None
        updates.request(True)
        return dict(courses=len(rows.courses), assignments=len(rows))
    finally:
        sync_lock.release()


@app.post("/api/dev/quercus")
async def development_connection(request: Request):
    if not conn.DEV or conn.CANVAS != conn.QUERCUS:
        raise HTTPException(404, "Unavailable")
    if (
        request.headers.get("origin") != conn.ORIGIN
        or request.headers.get("content-type", "").split(";")[0] != "application/json"
    ):
        raise HTTPException(403, "Open this form in the local planner.")
    try:
        if int(request.headers["content-length"]) > 8192:
            raise ValueError()
        with db() as s:
            zone = ZoneInfo(s["zone"])
        fields = dev_input(await request.json(), zone)
    except Exception:
        raise HTTPException(
            422,
            "Check the credential and select its actual expiry within the next 30 days.",
        ) from None
    return await run_in_threadpool(dev_connect, *fields)


class Feed(Model):
    url: str = Field(max_length=4096)


@app.post("/api/feed")
def feed(data: Feed):
    try:
        url = conn.checked_feed(data.url) if data.url else ""
    except ValueError:
        raise HTTPException(
            422,
            "Use a private .ics link from the configured Canvas host. Other trusted feeds go in .env.",
        ) from None
    with db() as s:
        if "canvas" in s["auth"]:
            raise HTTPException(409, "Disconnect Canvas first.")
        s["calendarUrl"] = url
        if conn.source_id(s) != s["baseline"]:
            clear_remote(s)
    wake.set()
    return True


@app.post("/api/sync")
def manual_sync():
    sync(force_updates=True)
    return True


class SoftwareAction(Model):
    action: Literal["check", "install"]
    tag: str = Field(default="", max_length=24)
    confirm: bool = False


@app.get("/api/software")
def software_status():
    return releases.public()


@app.post("/api/software")
def software(data: SoftwareAction, request: Request):
    if request.headers.get("origin") != conn.ORIGIN or (
        data.action == "install" and not data.confirm
    ):
        raise HTTPException(403, "Confirm this release in the local planner.")
    with db() as s:
        if data.action == "install" and (
            planner.busy.locked()
            or (s["focus"]["active"] or {}).get("since") is not None
        ):
            raise HTTPException(
                409, "Pause your timer and finish AI requests before updating."
            )
        if not releases.start(data.action, data.tag):
            raise HTTPException(
                409, "Check for updates in the installed desktop app first."
            )
    return releases.public()


class UpdateAction(Model):
    action: Literal["on", "off", "hide", "restore", "mail-on", "mail-off"]
    marker: str = Field(default="", max_length=24)


@app.post("/api/course-updates")
def update_preferences(data: UpdateAction):
    with db() as s:
        info = updates.public(s)
        if not info or not info["allowed"]:
            raise HTTPException(409, "Course updates require Canvas access.")
        if data.action == "mail-on":
            if not info["on"] or not ("gmail" in s["auth"] or "apple" in s["auth"]):
                raise HTTPException(
                    409, "Enable course updates and connect your email first."
                )
            s["courseMail"] = True
        elif data.action == "mail-off":
            updates.disable_mail(s)
        elif data.action == "hide":
            if data.marker not in {m["id"] for m in info["markers"]}:
                raise HTTPException(409, "This notice changed. Reopen the calendar.")
            s["hiddenNotices"] = [*s.get("hiddenNotices", []), data.marker][-1000:]
        elif data.action == "restore":
            s.pop("hiddenNotices", None)
        else:
            updates.reset(s)
            updates.disable_mail(s)
            s["showUpdates"] = data.action == "on"
            if not s["showUpdates"]:
                chatgpt.stop_auto(s)
            if s["showUpdates"]:
                updates.request(True)
    return True


def available_addresses():
    if not conn.apple_available():
        raise HTTPException(404, "Apple Mail requires a Mac.")
    try:
        return conn.mail_accounts()
    except Exception:
        raise HTTPException(
            409,
            "Open Mail and allow access under System Settings → Privacy & Security → Automation, then try again.",
        ) from None


@app.post("/api/mail/accounts")
def mail_accounts():
    return available_addresses()


class MailAccount(Model):
    address: str = Field(min_length=3, max_length=254)


@app.post("/api/mail/apple")
def enable_apple(data: MailAccount):
    with mail_lock:
        if data.address not in available_addresses():
            raise HTTPException(409, "Choose an active Mail account on this Mac.")
        with db() as s:
            if "gmail" in s["auth"] or "apple" in s["auth"]:
                raise HTTPException(409, "Disconnect your current email first.")
            s["auth"]["apple"] = {"email": data.address}
            s.update(pending=[], mailError="", courseMail=False)
            s.setdefault("coachSettings", {})["email"] = False
    return True


@app.post("/api/mail/test")
def test_mail():
    with mail_lock:
        with db() as s:
            apple = s["auth"].get("apple")
            if not apple and "gmail" not in s["auth"]:
                raise HTTPException(409, "Connect your email first.")
            zone = s["zone"]
        try:
            conn.mail([], zone, apple)
        except Exception:
            raise HTTPException(
                409,
                "Check Mail and macOS Automation permission."
                if apple
                else "Check that Gmail API is enabled, then reconnect Gmail.",
            ) from None
    return True


class GoogleClient(Model):
    desktop: bool = False
    client_id: str = Field(
        pattern=r"^[a-zA-Z0-9_-]+\.apps\.googleusercontent\.com$", max_length=512
    )
    client_secret: str = Field(min_length=1, max_length=512)


@app.post("/api/google-client")
async def set_google(request: Request):
    # Never reflect malformed secrets in a FastAPI validation response.
    try:
        data = GoogleClient.model_validate(await request.json())
    except (ValueError, TypeError):
        raise HTTPException(
            422, "Choose the original Google desktop or web client JSON."
        ) from None
    with db() as s:
        if os.getenv("GOOGLE_CLIENT_ID") or "googleClient" in s or "gmail" in s["auth"]:
            raise HTTPException(409, "A Google client is already configured.")
        s["googleDesktop"] = data.desktop
        s["googleClient"] = data.model_dump(exclude={"desktop"})
    return True


@app.post("/api/google-client/remove")
def remove_google():
    with login_lock, mail_lock, db() as s:
        if "gmail" in s["auth"] or os.getenv("GOOGLE_CLIENT_ID"):
            raise HTTPException(
                409, "Disconnect Gmail first or check your local configuration."
            )
        s.pop("googleClient", None)
        s.pop("googleDesktop", None)
        attempts.pop("google", None)
        flows.pop("gmail", None)
    return True


login_lock = threading.Lock()
attempts = {}


@app.post("/api/login/{provider}")
def login(provider: Literal["chatgpt", "google"], request: Request, plan: bool = False):
    if plan and (provider != "chatgpt" or request.headers.get("origin") != conn.ORIGIN):
        raise HTTPException(403, "Authorize in Nortivation.")
    key = secrets.token_urlsafe(32)
    with login_lock, db() as s:
        if provider == "google" and not all(conn.config("gmail", s).values()):
            raise HTTPException(400, "Set up Google sign-in first.")
        url, attempt = conn.begin_login(provider, key, s, plan=plan)
        attempts[provider] = (key, now() + 600, attempt)
    res = JSONResponse({"url": url})
    res.set_cookie(
        "nortivation_signin", key, httponly=True, samesite="lax", max_age=600
    )
    return res


@app.get("/auth/callback")
@app.get("/callback/google")
def identity_callback(
    request: Request,
    state: str = "",
    code: str = "",
    client_id: str = "",
    error: str = "",
):
    provider = "chatgpt" if request.url.path == "/auth/callback" else "google"
    with login_lock:
        saved = attempts.get(provider)
        if (
            not saved
            or saved[0] != state
            or request.cookies.get("nortivation_signin") != state
        ):
            return RedirectResponse("/#failed")
        attempts.pop(provider)
        ok = False
        if code and not error and saved[1] >= now():
            try:
                conn.finish_login(provider, saved[2], code, client_id)
                ok = True
            except Exception:
                pass
    res = RedirectResponse("/#connected" if ok else "/#failed")
    res.delete_cookie("nortivation_signin")
    return res


@app.post("/api/signout")
def signout():
    with login_lock, chatgpt.guard, db() as s:
        attempts.clear()
        s.pop("identity", None)
        old = chatgpt.detach(s)
    return {"revoked": chatgpt.retire(old)}


@app.get("/")
def desktop_return(request: Request, state: str = "", code: str = "", error: str = ""):
    # Desktop clients redirect to the loopback root. Check state AND the
    # corresponding browser cookie in the usual callback for each flow.
    if state and (code or error):
        if state == request.cookies.get("nortivation_gmail"):
            return callback(request, "gmail", state, code, error)
        if state == request.cookies.get("nortivation_signin"):
            return identity_callback(request, state, code, error=error)
        return RedirectResponse("/#failed")
    return FileResponse(Path(__file__).parent / "web" / "index.html")


@app.post("/api/connect/{provider}")
def connect(provider: Provider):
    with mail_lock:
        with db() as s:
            if provider == "canvas" and s["auth"].get("canvas", {}).get("developer"):
                raise HTTPException(409, "Disconnect developer testing first.")
            if provider == "gmail" and "apple" in s["auth"]:
                raise HTTPException(409, "Disconnect Apple Mail first.")
        if not conn.enabled(provider):
            raise HTTPException(400, "Connect your account in Settings first.")
        key = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(48) if provider == "gmail" else None
        redirect = (
            conn.google_redirect("gmail")
            if provider == "gmail"
            else conn.ORIGIN + "/callback/canvas"
        )
        flows[provider] = (key, now() + 600, verifier, redirect)
        res = JSONResponse({"url": conn.authorize(provider, key, verifier, redirect)})
        res.set_cookie(
            "nortivation_" + provider, key, httponly=True, max_age=600, samesite="lax"
        )
        return res


@app.get("/callback/{provider}")
def callback(
    request: Request,
    provider: Provider,
    state: str = "",
    code: str = "",
    error: str = "",
):
    with mail_lock:
        saved = flows.get(provider)
        if (
            not saved
            or saved[0] != state
            or request.cookies.get("nortivation_" + provider) != state
        ):
            return RedirectResponse("/#failed")
        flows.pop(provider)
        target = "/#failed"
        if code and not error and saved[1] >= now():
            try:
                fields = dict(
                    grant_type="authorization_code", code=code, redirect_uri=saved[3]
                )
                if provider == "gmail":
                    fields["code_verifier"] = saved[2]
                auth = conn.exchange(provider, **fields)
                with db() as s:
                    if provider == "gmail":
                        if "apple" in s["auth"]:
                            raise ValueError("Active email changed")
                        s.update(pending=[], mailError="", courseMail=False)
                        s.setdefault("coachSettings", {})["email"] = False
                    elif s["auth"].get("canvas", {}).get("developer"):
                        raise ValueError("Active Canvas connection changed")
                    elif s["auth"].get("canvas", {}).get("user") != auth.get("user"):
                        clear_remote(s)
                    if provider == "canvas":
                        updates.reset(s)
                    s["auth"][provider] = auth
                wake.set()
                target = "/#connected"
            except Exception:
                pass
        res = RedirectResponse(target)
        res.delete_cookie("nortivation_" + provider)
        return res


def clear_remote(s):
    chatgpt.stop_auto(s)
    updates.reset(s)
    s.pop("showUpdates", None)
    updates.disable_mail(s)
    s.pop("noticeRetry", None)
    s.update(
        tasks={k: t for k, t in s["tasks"].items() if t["source"] == "local"},
        lastSync=0,
        baseline="",
        canvasCourses=[],
        error="",
    )
    s["alerts"] = [a for a in s["alerts"] if a["task"] in s["tasks"]]
    s["sent"] = {k: v for k, v in s["sent"].items() if k.split(":")[0] in s["tasks"]}
    reminders(s)


@app.post("/api/disconnect/{provider}")
def disconnect(provider: Literal["gmail", "apple", "canvas"]):
    with mail_lock, db() as s:
        if provider == "canvas":
            try:
                conn.forget_dev(s["auth"].get("canvas", {}))
            except Exception:
                raise HTTPException(
                    409, "Unlock Keychain and retry disconnecting."
                ) from None
        flows.pop(provider, None)
        if provider != "canvas" and provider not in s["auth"]:
            return True
        updates.disable_mail(s)
        s["auth"].pop(provider, None)
        if provider != "canvas":
            s.update(pending=[], mailError="", courseMail=False)
            s.setdefault("coachSettings", {})["email"] = False
        else:
            clear_remote(s)
    wake.set()
    return True


class TermDates(Model):
    name: str = Field(min_length=1, max_length=60)
    start: date
    end: date
    previous: date | None = None


@app.post("/api/term-dates")
def set_term_dates(data: TermDates):
    if (
        not 1971 <= data.start.year <= 2099
        or not 0 <= (data.end - data.start).days <= 366
    ):
        raise HTTPException(422, "Choose a term of at most one year.")
    with db() as s:
        periods = s.setdefault("termDates", [])
        dates = data.model_dump(mode="json", exclude={"previous"})
        if data.previous:
            periods[:] = [t for t in periods if t["start"] != data.previous.isoformat()]
        for t in [s["term"], *periods]:
            if t and not (t["end"] < dates["start"] or t["start"] > dates["end"]):
                raise HTTPException(
                    409, "These dates overlap another term. Edit that term instead."
                )
        periods.append(dates)
    return True


class Limits(Model):
    start: str = Field(pattern=T)
    end: str = Field(pattern=T)
    daily: list[int] = Field(min_length=7, max_length=7)


class WeekRequest(Model):
    week: date
    limits: Limits | None = None
    clear: bool = False


@app.post("/api/week-plan")
def make_week(data: WeekRequest):
    start = planner.monday(data.week)
    if not 1970 <= start.year <= 2099:
        raise HTTPException(422, "Choose a week between 1971 and 2099.")
    with db() as s:
        current = datetime.fromtimestamp(now(), ZoneInfo(s["zone"]))
        if start < planner.monday(current.date()):
            raise HTTPException(409, "Past plans are read-only.")
        plans = s.setdefault("weekPlans", {})
        key = start.isoformat()
        if data.clear:
            if key in plans:
                stamp = current.isoformat(timespec="minutes")[:16]
                keep = [
                    b
                    for b in plans[key]["slots"]
                    if b["day"] + "T" + b["start"] <= stamp
                ]
                if keep:
                    plans[key].update(slots=keep, missing=[])
                else:
                    del plans[key]
            return True
        if data.limits:
            limits = data.limits.model_dump()
            if limits["start"] >= limits["end"] or any(
                n < 0 or n > 720 for n in limits["daily"]
            ):
                raise HTTPException(
                    422,
                    "Choose a start before the end and up to 12 study hours per day.",
                )
            s["weekLimits"] = limits
        else:
            limits = plans.get(key, {}).get("limits") or s.get(
                "weekLimits", DEFAULT_LIMITS
            )
        plans[key] = insights.week_plan(s, start, limits, current)
        return plans[key]


class Plan(Model):
    direct: bool = False
    minutes: int = Field(ge=25, le=480)


@app.post("/api/plan")
def plan(data: Plan, request: Request):
    if data.direct and request.headers.get("origin") != conn.ORIGIN:
        raise HTTPException(403, "Continue in Nortivation.")
    if not planner.busy.acquire(False):
        raise HTTPException(409, "Plan in progress")
    try:
        with db() as s:
            snapshot = s
        if data.direct:
            key = snapshot.get("aiSession")
            chatgpt.require(snapshot, key)
            return planner.study(snapshot, data.minutes, lambda p: chatgpt.ask(p, key))
        return planner.study(snapshot, data.minutes)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            400,
            "No plan returned. Check open tasks, install the latest Codex CLI and run codex login with ChatGPT, or copy the prompt below.",
        ) from None
    finally:
        planner.busy.release()


app.include_router(coach.router)
app.include_router(briefs.router)
app.mount("/", StaticFiles(directory=Path(__file__).parent / "web", html=True))
