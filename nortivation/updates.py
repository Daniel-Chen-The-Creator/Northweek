"""Read visible course notices and annotate individual timetable occurrences locally."""

import re
import threading
import time
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx

from . import connections as conn
from .store import db
from .timetable import DAYS

SOURCES = ("Announcement", "Module", "Page")
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
MON = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
DATE = re.compile(
    rf"\b(?:(\d{{4}})-(\d{{1,2}})-(\d{{1,2}})|({MON})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(\d{{4}}))?|(\d{{1,2}})(?:st|nd|rd|th)?\s+({MON})\.?(?:,?\s+(\d{{4}}))?)\b",
    re.I,
)
WEEK = re.compile(r"\b(?:week|wk)\s*#?\s*(\d{1,2})\b", re.I)
DAY = re.compile(
    r"\b(Mon(?:day)?|Tue(?:sday|s)?|Wed(?:nesday)?|Thu(?:rsday|rs)?|Fri(?:day)?|Sat(?:urday)?|Sun(?:day)?)\b",
    re.I,
)
REL = re.compile(r"\b(today|tomorrow|this week|next week)\b", re.I)
SESSION = r"(?:practicals?|tutorials?|lectures?|labs?|laborator(?:y|ies)|classes|class|PRA|TUT|LEC|LAB)"
SECTION = re.compile(rf"\b({SESSION})(?:\s*[-#]?\s*(\d{{3,4}}))?\b", re.I)
CHANGE = re.compile(
    rf"\b(?:no|without)\s+(?:(?:a|any|more|in[- ]person|scheduled|live|regular|online)\s+){{0,3}}{SESSION}(?:\s*[-#]?\s*\d{{3,4}})?\b(?=\s*(?:[.!?,:;()/–—-]|$|this\b|next\b|on\b|in\b|for\b|during\b|today\b|tomorrow\b|will\b|sessions?\b|meetings?\b|scheduled\b|week\b|and\b|or\b|{MON}\b|{DAY.pattern}))"
    r"|\b(?:cancel(?:led|ed|lation|lations)|called off|rescheduled|postponed|moved(?: (?:to|online|from))?|(?:room|location|venue|time|classroom) (?:change(?:d)?|update|switch|has changed|will change|is now)|new (?:room|time|location|classroom|venue)|(?:now|will|instead) (?:start|meet|begin)(?:s)? at|relocated|will not (?:be held|meet|run|take place)|won't (?:meet|run|be held)|not meeting)\b",
    re.I,
)
UNCERTAIN = re.compile(
    r"\b(?:if|unless|possibly|might|may be|could|tentative|not (?:be |been |being )?cancel(?:led|ed)|not (?:be |been |being )?postponed|no (?:room|time|location) change|reinstated|except|instead|as usual|still (?:on|meeting)|no change|correction|only|some sections|ignore)\b|\?",
    re.I,
)
PREP = re.compile(
    r"\b(?:bring|read|reading[s]?|pre[- ]?lab|prepare|preparation|submit|hand in|turn in|complete|finish|review|watch|practice|do|due|homework|worksheet|problem set|quiz(?:zes)?|to[- ]?do|required)\b",
    re.I,
)
TOPIC = re.compile(
    r"\b(?:cover(?:ing)?|discuss|learn|explore|focus on|topics?|chapters?|syllabus|lecture(?:s)?\s+\d+|agenda|introduce|overview|objectives?|slides|material)\b",
    re.I,
)
COURSE = re.compile(r"(?<![A-Z])([A-Z]{2,6})[\s-]?(\d{3,4})(?!\d)")
SPACES = re.compile(r"\s+")
MAX_ROWS = 120


class Plain(HTMLParser):
    """Keep headings and table rows together. Drop markup, URLs and hidden scripts."""

    def __init__(self):
        super().__init__()
        self.chunks = []
        self.ignore = 0
        self.headers = []
        self.row = None
        self.complex_table = False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "template"):
            self.ignore += 1
        if self.ignore:
            return
        if tag == "table":
            self.headers = []
            self.complex_table = False
        if tag == "tr":
            self.row = []
        if tag in ("th", "td") and self.row is not None:
            if any(k in ("colspan", "rowspan") and v != "1" for k, v in attrs):
                self.complex_table = True
            self.row.append([])
        if self.row is not None:
            return
        if tag in ("p", "br", "li", "div", "tr", "h1", "h2", "h3", "h4", "h5", "h6"):
            self.chunks.append("\n")
        if tag in ("th", "td"):
            self.chunks.append(" ")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "template"):
            self.ignore = max(0, self.ignore - 1)
        if self.ignore:
            return
        if tag == "tr" and self.row is not None:
            cells = [clean(" ".join(c)) for c in self.row]
            self.row = None
            self.table_row(cells)
        if self.row is not None:
            return
        if tag in ("p", "li", "div", "tr", "h1", "h2", "h3", "h4", "h5", "h6"):
            self.chunks.append("\n")

    def handle_data(self, data):
        if self.ignore:
            return
        if self.row:
            self.row[-1].append(data)
        elif self.row is None:
            self.chunks.append(data)

    def table_row(self, cells):
        """Keep 'None' in a practical column separate from a lecture on the same row."""
        if not cells or self.complex_table:
            return
        if re.fullmatch(r"(?:week|wk|date|week of)[. #]*", cells[0], re.I):
            self.headers = cells
            return
        if self.headers:
            if len(self.headers) != len(cells):
                return
            when = cells[0]
            if when.isdigit() and self.headers[0].lower().startswith(("w", "wk")):
                when = "Week " + when
            if not has_time(when):
                return
            for name, value in zip(self.headers[1:], cells[1:]):
                if not value or not re.search(r"\w", value):
                    continue
                if not sections(name) and value.casefold() in ("none", "no", "n/a"):
                    continue
                self.chunks.append(f"\n{when} · {name} · {value}\n")
        else:
            self.chunks.append("\n" + " ".join(cells) + "\n")


def clean(text):
    text = re.sub(r"(?:https?://|www\.)\S+", "[link]", text, flags=re.I)
    return SPACES.sub(" ", text.replace("’", "'")).strip()


def lines(body):
    parser = Plain()
    parser.feed((body or "")[:90000])
    parser.close()
    for line in "".join(parser.chunks).splitlines()[:400]:
        for part in re.split(
            r"(?<=[!?;])\s+|(?<!\bJan)(?<!\bFeb)(?<!\bMar)(?<!\bApr)(?<!\bJun)(?<!\bJul)(?<!\bAug)(?<!\bSep)(?<!\bOct)(?<!\bNov)(?<!\bDec)\.\s+(?=[A-Z])",
            clean(line),
        ):
            if part.strip():
                yield part.strip()[:600]


def monday(d):
    return d - timedelta(days=d.weekday())


def local_day(value, zone):
    if not value:
        return None
    instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return instant.astimezone(zone).date() if instant.tzinfo else instant.date()


def calendar_date(match, anchor, term):
    y, m, d, ma, da, ya, db, mb, yb = match.groups()
    if y:
        return date(int(y), int(m), int(d))
    month = MONTHS.index((ma or mb)[:3].lower()) + 1
    day = int(da or db)
    if ya or yb:
        return date(int(ya or yb), month, day)
    if not anchor and not term:
        raise ValueError()
    ref = anchor or date.fromisoformat(term["start"])
    choices = []
    for year in range(ref.year - 1, ref.year + 2):
        try:
            choices.append(date(year, month, day))
        except ValueError:
            pass
    if term and (not anchor or term["start"] <= anchor.isoformat() <= term["end"]):
        within = [d for d in choices if term["start"] <= d.isoformat() <= term["end"]]
        if len(within) == 1:
            return within[0]
    if not anchor:
        raise ValueError()
    return min(choices, key=lambda day: abs((day - ref).days))


def has_time(text):
    return any(r.search(text) for r in (DATE, WEEK, REL, DAY))


def target(text, anchor, term):
    """Return (specific day, Monday of target week, ambiguous). No rolling 'this week'."""
    dates = list(DATE.finditer(text))
    weeks = set(WEEK.findall(text))
    days = {
        next(i for i, d in enumerate(DAYS) if d[:3].lower() == k[:3].lower())
        for k in DAY.findall(text)
    }
    rel = {m.lower() for m in REL.findall(text)}
    if any(len(seq) > 1 for seq in (dates, weeks, days, rel)) or re.search(
        r"\b(?:weeks|wk)\s*\d+\s*[-–,&/]|(?:\d{1,2}/){1,2}\d{1,4}\b|\b(?:last|following) week\b",
        text,
        re.I,
    ):
        return None, None, True
    exact = week = None
    if dates:
        try:
            exact = calendar_date(dates[0], anchor, term)
        except (ValueError, OverflowError):
            return None, None, True
        if re.search(
            r"week (?:of|starting|beginning)\s*$", text[: dates[0].start()], re.I
        ):
            week, exact = monday(exact), None
    if weeks:
        if not term or not int(next(iter(weeks))):
            return None, None, True
        start = date.fromisoformat(term["start"])
        end = date.fromisoformat(term["end"])
        candidate = monday(start) + timedelta(weeks=int(next(iter(weeks))) - 1)
        if (
            candidate > end
            or (week and candidate != week)
            or (
                anchor
                and not start - timedelta(days=21) <= anchor <= end + timedelta(days=7)
            )
        ):
            return None, None, True
        week = candidate
    if rel:
        if not anchor:
            return None, None, True
        tag = next(iter(rel))
        when = anchor + timedelta(
            days={"this week": 0, "next week": 7, "tomorrow": 1, "today": 0}[tag]
        )
        if week and monday(when) != week:
            return None, None, True
        if tag in ("today", "tomorrow"):
            if exact and exact != when:
                return None, None, True
            exact = when
        week = monday(when)
    if days:
        weekday = next(iter(days))
        if exact and exact.weekday() != weekday:
            return None, None, True
        if not exact:
            if week:
                exact = week + timedelta(days=weekday)
            elif anchor:
                exact = anchor + timedelta(days=(weekday - anchor.weekday()) % 7)
            else:
                return None, None, True
    if exact and week and monday(exact) != week:
        return None, None, True
    return exact, week, False


def course_codes(name):
    # Section labels such as LEC0101 recur across unrelated subjects.
    return {
        a + b
        for a, b in COURSE.findall(name.upper())
        if a not in ("LEC", "TUT", "PRA", "LAB", "SEM")
    }


def same_course(a, b):
    return a.casefold() == b.casefold() or bool(course_codes(a) & course_codes(b))


def in_session(course, start, end, zone):
    """Reject incompatible offerings, even when the course code is reused."""
    # A timetable may begin on the Monday before term, e.g. Dec 28 for
    # January classes. Do not count a few days of overlap at the edges.
    margin = min(timedelta(days=6), (end - start) // 2)
    core_start, core_end = start + margin, end - margin
    for field in ("start", "termStart", "end", "termEnd"):
        try:
            day = local_day(course.get(field), zone)
        except (ValueError, TypeError, AttributeError, OverflowError):
            continue
        if day and (
            day > core_end if field in ("start", "termStart") else day < core_start
        ):
            return False
    # Some schools supply a label but no dates. Use only unambiguous labels,
    # allowing multi-term names like "Fall 2026 / Winter 2027" to pass.
    label = course.get("termName") or ""
    seasons = re.findall(r"\b(fall|autumn|winter|summer)\b", label.lower())
    years = re.findall(r"\b20\d{2}\b", label)
    if len(seasons) == len(years) == 1 and not re.search(r"\d\s*[-/]\s*\d", label):
        first = {"fall": 9, "autumn": 9, "winter": 1, "summer": 5}[seasons[0]]
        year = int(years[0])
        if (core_end.year, core_end.month) < (year, first) or (
            core_start.year,
            core_start.month,
        ) > (year, first + 3):
            return False
    if conn.CANVAS == conn.QUERCUS:
        # U of T F/S identifies a half-session, including the two summer halves.
        tags = set(
            re.findall(r"\d{3,4}[HY]\d?[\s_-]+([FSY])\b", course["code"].upper())
        )
        if len(tags) == 1 and "Y" not in tags:
            months = range(
                core_start.month - 1,
                12 * (core_end.year - core_start.year) + core_end.month,
            )
            eligible_months = (
                {5, 6, 9, 10, 11, 12} if "F" in tags else {1, 2, 3, 4, 7, 8}
            )
            return any(m % 12 + 1 in eligible_months for m in months)
    return True


def timetable_courses(s):
    """Scope derived notes to the saved timetable, independently of assignments."""
    term = s.get("term")
    if not term or not term["meetings"]:
        return []
    start, end = date.fromisoformat(term["start"]), date.fromisoformat(term["end"])
    zone = ZoneInfo(s["zone"])
    codes = {meeting["code"] for meeting in term["meetings"]}
    return [
        c
        for c in s.get("canvasCourses", [])
        if any(same_course(c["code"], code) for code in codes)
        and in_session(c, start, end, zone)
    ]


def sections(text):
    found = set()
    for name, number in SECTION.findall(text):
        k = name.upper()[:3]
        if k in ("PRA", "LAB"):
            k = "LAB"
        found.add((k, number))
    return found


def match_classes(term, course, types, exact, week):
    if not term or not (exact or week):
        return []
    result = []
    start = date.fromisoformat(term["start"])
    for i, m in enumerate(term["meetings"]):
        if not same_course(course, m["code"]):
            continue
        if types and not any(
            (kind == "CLA" or kind == other) and (not n or n == num)
            for kind, n in types
            for other, num in sections(m["section"])
        ):
            continue
        day = (week or monday(exact)) + timedelta(days=m["day"])
        if exact and day != exact:
            continue
        value = day.isoformat()
        parity = ((day - monday(start)).days // 7) % 2
        if (
            not term["start"] <= value <= term["end"]
            or value in term["skip"]
            or m["repeat"] not in (1, 2 + parity)
        ):
            continue
        result.append(dict(day=value, index=i))
    return result


def interpret(doc, term, zone):
    title = clean(doc["title"])[:200]
    source = doc["source"]
    anchor = local_day(doc.get("stamp"), zone)
    posted = anchor.isoformat() if anchor else None
    base = dict(
        title=title, source=source, course=doc["course"], url=doc["url"], posted=posted
    )
    evidence = list(lines(doc.get("body")))
    context = title
    if source == "Announcement" and not has_time(title):
        dated = [line for line in evidence if has_time(line)]
        if len(dated) == 1:
            context = dated[0]

    def make(kind, excerpt, day, links, review, reason):
        key = conn.fingerprint(str((doc["url"], title, excerpt, kind, day, links)))
        return dict(
            **base,
            id=key,
            kind=kind,
            excerpt=excerpt[:420],
            day=day,
            links=links,
            review=review,
            reason=reason,
        )

    emitted = set()
    for snippet in [title, *evidence]:
        if not snippet:
            continue
        if (
            has_time(snippet)
            and len(snippet) < 95
            and (snippet.endswith(":") or WEEK.match(snippet) or DATE.match(snippet))
            and not CHANGE.search(snippet)
        ):
            context = snippet
        # A column headed 'Tutorials' often consists of rows like 'Week 3 — None'.
        empty_session = bool(
            (sections(title) or sections(snippet))
            and has_time(snippet)
            and re.search(
                r"(?:\s|^)(?:none|no session|no meeting|not running|no class|no tutorial|no practical)[.!]?$",
                snippet,
                re.I,
            )
        )
        change = bool(CHANGE.search(snippet)) or empty_session
        prepare = bool(PREP.search(snippet)) and not re.search(
            r"\b(?:no|not|don't|do not)\s+(?:need|have|submit|bring|read|pre[- ]?lab|lab report|homework|quiz|worksheet|assignment|do)\b",
            snippet,
            re.I,
        )
        topic = bool(TOPIC.search(snippet)) or bool(
            source == "Module"
            and re.match(r"^(?:week|wk)\s*#?\s*\d+\s*[:·–—-]\s*[a-z]", snippet, re.I)
        )
        if (
            not change
            and not prepare
            and not topic
            and re.search(
                r"\bno (?:lab report|tutorial solutions?|quiz|worksheet|homework)\b",
                snippet,
                re.I,
            )
        ):
            continue
        if (
            source != "Announcement"
            and not change
            and not prepare
            and not topic
            and re.fullmatch(r"(?:week|wk)\s*#?\s*\d+[: ]*", snippet, re.I)
        ):
            continue
        if not (
            change
            or prepare
            or topic
            or (
                has_time(snippet) and (SECTION.search(snippet) or SECTION.search(title))
            )
        ):
            continue
        kind = "Class change" if change else "Prepare" if prepare else "Topic"
        if (
            kind == "Prepare"
            and re.search(r"\bquiz(?:zes)?\b", snippet, re.I)
            and not re.search(
                r"\b(?:no|not|cancel\w*|practice|review|feedback|solutions?|answers?|grades?|results?|marks?)\b",
                snippet,
                re.I,
            )
        ):
            kind = "Quiz"
        time_text = snippet if has_time(snippet) else context
        typed = sections(snippet) or sections(context) or sections(title)
        if (
            snippet != title
            and WEEK.search(context)
            and DAY.search(snippet)
            and not (
                REL.search(snippet) or WEEK.search(snippet) or DATE.search(snippet)
            )
        ):
            time_text = context + " " + snippet
        if not typed and re.search(r"\bpre[- ]?lab\b", snippet, re.I):
            typed = {("LAB", "")}
        if (
            not typed
            and topic
            and re.search(r"\b(?:cover|discuss|lecture|class)\b", snippet, re.I)
        ):
            typed = {("LEC", "")}
        exact, week, ambiguous = target(time_text, anchor, term)
        if (
            not exact
            and not week
            and source == "Announcement"
            and anchor
            and not ambiguous
            and re.search(
                r"\bnext (?:lecture|tutorial|practical|lab|class)\b", snippet, re.I
            )
        ):
            upcoming = []
            for start in (
                monday(anchor),
                monday(anchor) + timedelta(days=7),
                monday(anchor) + timedelta(days=14),
            ):
                upcoming.extend(
                    x["day"]
                    for x in match_classes(term, doc["course"], typed, None, start)
                    if x["day"] > posted
                )
            if upcoming:
                exact = date.fromisoformat(min(upcoming))
        unsure = (
            ambiguous
            or bool(UNCERTAIN.search(snippet))
            or (
                change
                and (
                    not typed
                    or len(typed) > 1
                    or re.search(
                        r"\b(?:not|never|no longer)\s+(?:being |been |be )?(?:moved|rescheduled|changed|relocated)\b",
                        snippet,
                        re.I,
                    )
                )
            )
        )
        if (
            source == "Page"
            and REL.search(time_text)
            and not (WEEK.search(time_text) or DATE.search(time_text))
        ):
            # Editing an old page need not mean 'this week' changed.
            unsure = True
        links = [] if unsure else match_classes(term, doc["course"], typed, exact, week)
        if not typed and len(links) > 1:
            links = []
        if change and not links:
            unsure = True
        if not exact and not links:
            unsure = True
        if unsure:
            links = []
        # A week number alone does not identify Monday. Unmatched notes stay
        # in Check without a calendar date until a meeting can be identified.
        day = (
            exact.isoformat()
            if exact
            else min(
                (ref["day"] for ref in links),
                default=None if week else posted,
            )
        )
        reason = (
            "Check the original date and section"
            if unsure
            else "Matched to timetable"
            if links
            else "Date in course material"
        )
        excerpt = (
            snippet
            if time_text == snippet or time_text == title
            else f"{time_text} · {snippet}"
        )
        if snippet == title and evidence and (change or len(evidence) == 1):
            excerpt = f"{title} · {evidence[0]}"
        # Never present an ambiguous or negated notice as a confirmed cancellation.
        if change and (
            unsure
            or any(UNCERTAIN.search(line) for line in evidence)
            and snippet == title
        ):
            kind, links, unsure, reason = (
                "Check class",
                [],
                True,
                "Verify the original notice before changing plans",
            )
        item = make(kind, excerpt, day, links, unsure, reason)
        if item["id"] not in emitted:
            emitted.add(item["id"])
            yield item
        if len(emitted) >= 20:
            return
    if source == "Announcement" and not emitted:
        yield make(
            "Announcement",
            " ".join(evidence)[:420] or title,
            posted,
            [],
            False,
            "Posted on this date",
        )


def visible(obj):
    return (
        obj.get("published") is not False
        and not obj.get("locked_for_user")
        and obj.get("state") != "locked"
        and obj.get("workflow_state")
        not in ("deleted", "unpublished", "post_delayed", "draft")
    )


def documents(client, key, course, source, today):
    cid = int(course["id"])
    path = f"courses/{cid}"
    origin = f"{conn.CANVAS}/{path}"

    def get(suffix, params):
        return conn.pages(client, path + suffix, key, params)

    def doc(title, url, body="", stamp=None):
        return dict(
            course=course["code"],
            source=source,
            title=title,
            url=origin + url,
            body=body,
            stamp=stamp,
        )

    if source == "Announcement":
        params = {
            "context_codes[]": f"course_{cid}",
            "start_date": (today - timedelta(days=28)).isoformat(),
            "end_date": (today + timedelta(days=1)).isoformat(),
            "active_only": "true",
        }
        for a in conn.pages(client, "announcements", key, params):
            if (
                not visible(a)
                or a.get("context_code", f"course_{cid}") != f"course_{cid}"
            ):
                continue
            stamp = a.get("posted_at") or a.get("created_at")
            if (
                not stamp
                or datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
                > time.time()
            ):
                continue
            yield doc(
                a.get("title") or "Announcement",
                f"/discussion_topics/{int(a['id'])}",
                a.get("message"),
                stamp,
            )
    elif source == "Module":
        for mod in get("/modules", {"include[]": ["items", "content_details"]}):
            if not visible(mod):
                continue
            mid = int(mod["id"])
            name = mod.get("name") or "Module"
            yield doc(name, f"/modules#module_{mid}")
            items = mod.get("items")
            if items is None or len(items) < (mod.get("items_count") or 0):
                items = get(f"/modules/{mid}/items", {"include[]": "content_details"})
            heading = ""
            for item in items:
                details = item.get("content_details") or {}
                if not visible(item) or not visible(details):
                    continue
                title = item.get("title") or ""
                if item.get("type") == "SubHeader":
                    heading = title
                elif item.get("type") == "Assignment":
                    continue
                if not title:
                    continue
                prefix = heading if heading and has_time(heading) else name
                if (
                    heading
                    and heading != title
                    and not has_time(heading)
                    and sections(heading)
                    and not sections(title)
                ):
                    title = heading + " · " + title
                if (
                    sections(name)
                    and not sections(title)
                    and has_time(title)
                    and not CHANGE.search(name)
                ):
                    title = name + " · " + title
                if (
                    not has_time(title)
                    and prefix != title
                    and not CHANGE.search(prefix)
                ):
                    title = f"{prefix} · {title}"
                yield doc(title, f"/modules/items/{int(item['id'])}")
    else:
        for page in get(
            "/pages", {"include[]": "body", "sort": "updated_at", "order": "desc"}
        ):
            if not visible(page):
                continue
            slug = str(page.get("url") or page.get("page_id") or "")
            if not slug or slug in (".", ".."):
                continue
            yield doc(
                page.get("title") or "Page",
                "/pages/" + quote(slug, safe=""),
                page.get("body"),
                page.get("updated_at") or page.get("created_at"),
            )


def read_source(client, key, course, source, term, zone, today):
    markers = {}
    clipped = False
    for i, doc in enumerate(documents(client, key, course, source, today)):
        if i >= 350 or len(markers) >= MAX_ROWS:
            clipped = True
            break
        for item in interpret(doc, term, zone):
            markers[item["id"]] = item
    return list(markers.values())[:MAX_ROWS], clipped or len(markers) > MAX_ROWS


# An independent worker never holds the planner database while waiting for Canvas.
gate = threading.Lock()
requested = threading.Event()
full = threading.Event()


def request(force=False):
    if force:
        full.set()
    requested.set()


def worker(stop):
    while not stop.is_set():
        requested.wait()
        requested.clear()
        if stop.is_set():
            return
        force = full.is_set()
        full.clear()
        try:
            scan(force, stop)
        except Exception:
            print(
                "Course updates unavailable. Assignment sync is independent.",
                flush=True,
            )


def enabled(s):
    auth = s["auth"].get("canvas", {})
    return bool(auth.get("developer") or auth.get("courseUpdates")) and s.get(
        "showUpdates", True
    )


def disable_mail(s):
    s.pop("courseMail", None)
    s["pending"] = [a for a in s.get("pending", []) if not a.get("courseNotice")]


def new_notices(s, old, entry, today):
    """Use a complete first read as a baseline. Warn only about specific upcoming meetings."""
    if (
        not old.get("checked")
        or entry.get("error")
        or old.get("clipped")
        or entry.get("clipped")
    ):
        return
    previous = {x["id"] for x in old.get("items", [])}
    hidden = set(s.get("hiddenNotices", []))
    for item in entry["items"]:
        if (
            item["kind"] not in ("Class change", "Quiz")
            or item["review"]
            or item["id"] in previous | hidden
        ):
            continue
        dates = sorted(
            {ref["day"] for ref in item["links"] if ref["day"] >= today.isoformat()}
        )
        if not dates:
            continue
        stamp = int(time.time())
        key = "course-" + conn.fingerprint(
            str(
                (
                    entry["offering"]["id"],
                    item["kind"],
                    item["links"],
                    clean(item["excerpt"]).casefold(),
                )
            )
        )
        if key in s["sent"]:
            continue
        s["sent"][key] = stamp
        label = ", ".join(dates[:4])
        alert = dict(
            key=key,
            task=key,
            courseNotice=item["id"],
            course=item["course"],
            title=label + " · " + item["excerpt"][:220],
            kind=item["kind"] + " · verify",
            at=stamp,
            read=False,
            due=None,
        )
        s["alerts"].insert(0, alert)
        del s["alerts"][150:]
        if s.get("courseMail") and ("gmail" in s["auth"] or "apple" in s["auth"]):
            s["pending"].append(alert)


def reset(s):
    s["alerts"] = [a for a in s.get("alerts", []) if not a.get("courseNotice")]
    s["pending"] = [a for a in s.get("pending", []) if not a.get("courseNotice")]
    for k in ("courseNotices", "hiddenNotices"):
        s.pop(k, None)
    s["noticeGeneration"] = s.get("noticeGeneration", 0) + 1


def scan(force=False, stop=None):
    if not gate.acquire(False):
        return
    try:
        with db() as s:
            if not enabled(s):
                return
            courses = timetable_courses(s)
            auth = s["auth"]["canvas"]
            if (
                auth.get("developer")
                and conn.dev_status(auth, int(time.time())) != "Connected"
            ):
                return
            if time.time() < s.get("noticeRetry", 0):
                return
            account = conn.source_id(s)
            generation = s.get("noticeGeneration", 0)
            term = s.get("term")
            zone = ZoneInfo(s["zone"])
            cache = s.get("courseNotices", {})
        if not courses:
            return
        today = datetime.fromtimestamp(time.time(), zone).date()
        key = conn.token("canvas")["access"]
        with httpx.Client(
            timeout=10, trust_env=False, follow_redirects=False
        ) as client:
            for source in SOURCES:
                for course in courses:
                    if stop and stop.is_set():
                        return
                    slot = f"{course['id']}:{source}"
                    old = cache.get(slot, {})
                    if old.get("offering") != course:
                        old = {}
                    wait = (
                        conn.POLL if source == "Announcement" else max(900, conn.POLL)
                    )
                    if old.get("error"):
                        wait = max(wait, 900)
                    if not force and time.time() < old.get("attempt", 0) + wait - 2:
                        continue
                    error = ""
                    retry = 0
                    try:
                        items, clipped = read_source(
                            client, key, course, source, term, zone, today
                        )
                        entry = dict(
                            items=items, checked=int(time.time()), clipped=clipped
                        )
                    except Exception as exc:
                        status = (
                            exc.response.status_code
                            if isinstance(exc, httpx.HTTPStatusError)
                            else None
                        )
                        error = {
                            401: "Access unavailable",
                            403: "Access denied",
                            404: "Unavailable",
                            429: "Rate limited",
                        }.get(status, "Could not refresh")
                        entry = {**old, "clipped": old.get("clipped", False)}
                        if status == 429:
                            header = exc.response.headers.get("Retry-After", "")
                            retry = int(time.time()) + max(
                                300,
                                int(header)
                                if header.isdigit() and len(header) < 9
                                else 0,
                            )
                    entry.update(
                        attempt=int(time.time()),
                        offering=course,
                        error=error,
                        course=course["code"],
                        source=source,
                    )
                    with db() as current:
                        if (
                            not enabled(current)
                            or conn.source_id(current) != account
                            or current.get("noticeGeneration", 0) != generation
                            or course not in current.get("canvasCourses", [])
                        ):
                            return
                        current.setdefault("courseNotices", {})[slot] = entry
                        new_notices(current, old, entry, today)
                        if retry:
                            current["noticeRetry"] = retry
                            return
    finally:
        gate.release()


def public(s):
    auth = s["auth"].get("canvas", {})
    if not auth:
        return None
    allowed = bool(auth.get("developer") or auth.get("courseUpdates"))
    roster = {c["id"]: c for c in timetable_courses(s)}
    slots = s.get("courseNotices", {}) if enabled(s) else {}
    issues = []
    markers = []
    last = 0
    hidden = set(s.get("hiddenNotices", []))
    paused = bool(s.get("error")) or (
        auth.get("developer") and conn.dev_status(auth, int(time.time())) != "Connected"
    )
    limited = s.get("noticeRetry", 0) > time.time()
    for entry in slots.values():
        # Filter before the first network request, including offline upgrades
        # from versions whose cache had no offering metadata.
        offering = entry.get("offering")
        if not offering or roster.get(offering["id"]) != offering:
            continue
        last = max(last, entry.get("checked", 0))
        if entry["error"] or entry["clipped"]:
            issues.append(
                f"{entry['course']} · {entry['source']} · {entry['error'] or 'Partial results'}"
            )
        for item in entry.get("items", []):
            if item["id"] in hidden:
                continue
            stale = bool(
                paused
                or limited
                or entry["error"]
                or time.time() - entry.get("checked", 0) > max(3600, 3 * conn.POLL)
            )
            markers.append(
                dict(item, stale=stale, links=[] if stale else item["links"])
            )
    return dict(
        allowed=allowed,
        mail=bool(s.get("courseMail")),
        courseIds=list(roster),
        on=enabled(s),
        checked=last,
        issues=issues,
        limited=limited,
        hidden=len(hidden),
        markers=markers,
        scanning=gate.locked() or requested.is_set(),
    )
