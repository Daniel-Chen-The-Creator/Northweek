"""Recover meetings using column centres and text anchors, independent of cell height."""

import csv
import io
import re
import statistics
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pdfplumber
from icalendar import Calendar, Event
from pydantic import BaseModel, ConfigDict, Field, model_validator

DAYS = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()
CODE = re.compile(r"[A-Z]{2,5}\d{3,4}[HY]\d?")
CLOCK = re.compile(r"(\d{1,2}):(\d\d)\s*(?:-|–|—|to)\s*(\d{1,2}):(\d\d)", re.I)
SECTION = re.compile(r"\b(LEC|TUT|PRA|LAB|SEM|STU|FLD|DRA|CLN|IND)\s*(\w*)")
T = r"^(?:[01]\d|2[0-3]):[0-5]\d$"


class Model(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class Meeting(Model):
    code: str = Field(min_length=1, max_length=40)
    section: str = Field(default="", max_length=50)
    room: str = Field(default="", max_length=90)
    day: int = Field(ge=0, le=6)
    start: str = Field(pattern=T)
    end: str = Field(pattern=T)
    repeat: int = Field(default=1, ge=1, le=3)  # 1 weekly, 2 first week, 3 second week

    @model_validator(mode="after")
    def check(self):
        if self.start >= self.end:
            raise ValueError("End must follow start.")
        return self


class Term(Model):
    name: str = Field(min_length=1, max_length=60)
    start: date
    end: date
    skip: list[date] = Field(default_factory=list, max_length=366)
    meetings: list[Meeting] = Field(max_length=250)

    @model_validator(mode="after")
    def dates(self):
        if (
            not 0 <= (self.end - self.start).days <= 366
            or not 1970 <= self.start.year <= 2099
        ):
            raise ValueError("Use a term of at most one year.")
        return self


def times(m):
    h, s, k, t = map(int, m.groups())
    if 1 <= h <= 7:
        h += 12
    if k < h and k < 12:
        k += 12
    if not (0 <= h < 24 and 0 <= k < 24 and s < 60 and t < 60 and (h, s) < (k, t)):
        raise ValueError("Ambiguous time")
    return f"{h:02}:{s:02}", f"{k:02}:{t:02}"


def parse_pdf(data):
    out = []
    warnings = []
    title = ""
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        if len(pdf.pages) > 8:
            raise ValueError("Too many pages")
        for page in pdf.pages:
            words = page.extract_words(x_tolerance=1.5, y_tolerance=2)
            heading = re.search(
                r"(\d{4}\s+(?:Winter|Fall|Summer|Spring))\s+Timetable",
                " ".join(w["text"] for w in words),
                re.I,
            )
            if heading:
                if title and title != heading[1]:
                    raise ValueError("One term per file")
                title = heading[1]
            headers = [w for w in words if w["text"] in DAYS]
            if len(headers) < 2:
                warnings.append(
                    f"Page {page.page_number} has no weekday header and was skipped."
                )
                continue
            centres = {DAYS.index(w["text"]): (w["x0"] + w["x1"]) / 2 for w in headers}
            spacing = statistics.median(
                [
                    b - a
                    for a, b in zip(
                        sorted(centres.values()), sorted(centres.values())[1:]
                    )
                ]
            )
            body = [w for w in words if w["top"] > headers[0]["bottom"]]
            footer = min(
                [
                    w["top"]
                    for w in body
                    if w["text"].startswith(("Student:", "Accurate", "https:"))
                ]
                + [page.height]
            )
            for day, x in centres.items():
                col = sorted(
                    [
                        w
                        for w in body
                        if x - spacing / 2 <= w["x0"] < x + spacing / 2
                        and w["top"] < footer
                    ],
                    key=lambda w: w["top"],
                )
                anchors = [w for w in col if CODE.fullmatch(w["text"])]
                for i, w in enumerate(anchors):
                    bound = anchors[i + 1]["top"] if i + 1 < len(anchors) else footer
                    block = [a for a in col if w["top"] - 1 <= a["top"] < bound - 1]
                    lines = []
                    for a in block:
                        if not lines or a["top"] - lines[-1][0]["top"] > 2:
                            lines.append([])
                        lines[-1].append(a)
                    text = " ".join(
                        " ".join(v["text"] for v in sorted(line, key=lambda v: v["x0"]))
                        for line in lines
                    )
                    m = CLOCK.search(text)
                    sec = SECTION.search(text)
                    if not m or not sec:
                        warnings.append(
                            f"Check {DAYS[day]} {w['text']} manually. Missing time or section."
                        )
                        continue
                    start, end = times(m)
                    room = text[m.end() :].strip()
                    out.append(
                        dict(
                            code=w["text"],
                            section=" ".join(sec.groups()).strip(),
                            day=day,
                            start=start,
                            end=end,
                            room=room[:90],
                            repeat=0 if "alternating" in text.lower() else 1,
                        )
                    )
    if not out:
        raise ValueError("No meetings")
    return dict(name=title, meetings=out, warnings=warnings)


def parse_csv(data):
    rows = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
    out = []
    for row in rows:
        if len(out) >= 250:
            raise ValueError("Too many rows")
        row["day"] = DAYS.index(row["day"].strip().title())
        out.append(Meeting(**row).model_dump())
    if not out:
        raise ValueError("Empty CSV")
    return dict(name="", meetings=out, warnings=[])


def occurrences(term):
    start = date.fromisoformat(term["start"])
    monday = start - timedelta(days=start.weekday())
    day = start
    while day <= date.fromisoformat(term["end"]):
        week = (day - monday).days // 7
        if day.isoformat() not in term["skip"]:
            for item in term["meetings"]:
                if day.weekday() == item["day"] and item["repeat"] in (1, 2 + week % 2):
                    yield day, item
        day += timedelta(days=1)


def export(state):
    cal = Calendar()
    cal.add("prodid", "-//Nortivation//Student planner//EN")
    cal.add("version", "2.0")
    zone = ZoneInfo(state["zone"])

    def add(uid, title, start, end=None, room=""):
        event = Event()
        event.add("uid", uid + "@nortivation.local")
        event.add("dtstamp", datetime.now(timezone.utc))
        event.add("summary", title)
        event.add("dtstart", start.astimezone(timezone.utc))
        if end:
            event.add("dtend", end.astimezone(timezone.utc))
        if room:
            event.add("location", room)
        cal.add_component(event)

    if state["term"]:
        for index, (day, m) in enumerate(occurrences(state["term"])):

            def local(t, day=day):
                return datetime.fromisoformat(f"{day}T{t}").replace(tzinfo=zone)

            add(
                f"{day}-{index}",
                m["code"] + " " + m["section"],
                local(m["start"]),
                local(m["end"]),
                m["room"],
            )
    for t in state["tasks"].values():
        if not t["done"] and t.get("block"):
            block = t["block"]
            local_day = block["day"]
            add(
                t["id"] + "-plan",
                t["course"] + " · " + t["title"],
                datetime.fromisoformat(local_day + "T" + block["start"]).replace(
                    tzinfo=zone
                ),
                datetime.fromisoformat(local_day + "T" + block["end"]).replace(
                    tzinfo=zone
                ),
            )
        if not t["done"] and t["due"]:
            add(
                t["id"],
                t["course"] + " · " + t["title"],
                datetime.fromtimestamp(t["due"], zone),
            )
    return cal.to_ical()
