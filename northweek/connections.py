"""OAuth authorization-code clients, Canvas pagination, and limited iCalendar fallback."""

import base64
import hashlib
import os
import time
from datetime import datetime
from datetime import time as clock
from email.message import EmailMessage
from urllib.parse import urlencode, urlparse
from zoneinfo import ZoneInfo

import httpx
from icalendar import Calendar

from .store import db, digest

ORIGIN = "http://127.0.0.1:8765"
CANVAS = (os.getenv("CANVAS_BASE") or "https://q.utoronto.ca").rstrip("/")
FEED = os.getenv("CALENDAR_FEED", "").strip().replace("webcal://", "https://", 1)
POLL = max(60, int(os.getenv("SYNC_SECONDS") or 60))
SCOPES = "url:GET|/api/v1/courses url:GET|/api/v1/courses/:course_id/assignments"
GOOGLE = "https://oauth2.googleapis.com/token"


def valid_url(url):
    u = urlparse(url)
    return (
        u.scheme == "https"
        and u.hostname
        and not u.username
        and not u.password
        and not u.fragment
    )


if not valid_url(CANVAS) or urlparse(CANVAS).path or (FEED and not valid_url(FEED)):
    raise RuntimeError("Use an HTTPS Canvas origin and a trusted HTTPS calendar feed.")


def config(provider):
    p = "GOOGLE" if provider == "gmail" else "CANVAS"
    return {
        "client_id": os.getenv(p + "_CLIENT_ID"),
        "client_secret": os.getenv(p + "_CLIENT_SECRET"),
    }


def enabled(provider):
    return all(config(provider).values())


def authorize(provider, state):
    params = dict(
        response_type="code",
        client_id=config(provider)["client_id"],
        redirect_uri=f"{ORIGIN}/callback/{provider}",
        state=state,
    )
    if provider == "gmail":
        url = "https://accounts.google.com/o/oauth2/v2/auth"
        params.update(
            scope="openid email https://www.googleapis.com/auth/gmail.send",
            access_type="offline",
            prompt="consent",
        )
    else:
        url = CANVAS + "/login/oauth2/auth"
        params.update(scope=SCOPES)
    return url + "?" + urlencode(params)


def exchange(provider, **fields):
    url = GOOGLE if provider == "gmail" else CANVAS + "/login/oauth2/token"
    with httpx.Client(timeout=15, trust_env=False) as client:
        obj = (
            client.post(url, data={**config(provider), **fields})
            .raise_for_status()
            .json()
        )
        token = dict(
            access=obj["access_token"],
            refresh=obj.get("refresh_token") or fields.get("refresh_token"),
            expires=int(time.time()) + int(obj.get("expires_in", 3600)),
        )
        if not token["refresh"]:
            raise ValueError("No offline access")
        if provider == "gmail" and "code" in fields:
            me = (
                client.get(
                    "https://openidconnect.googleapis.com/v1/userinfo",
                    headers={"Authorization": "Bearer " + token["access"]},
                )
                .raise_for_status()
                .json()
            )
            if not me.get("email_verified"):
                raise ValueError("Email not verified")
            token["email"] = me["email"]
        if provider == "canvas" and "code" in fields:
            token["host"] = CANVAS
            token["user"] = str(obj["user"]["id"])
        return token


def token(provider):
    with db() as s:
        old = s["auth"][provider].copy()
    if old["expires"] > time.time() + 90:
        return old
    changed = exchange(
        provider, grant_type="refresh_token", refresh_token=old["refresh"]
    )
    with db() as s:
        if s["auth"].get(provider) != old:
            raise ValueError("Connection changed")
        s["auth"][provider].update(changed)
        return s["auth"][provider].copy()


def pages(client, path, key, params):
    url = CANVAS + "/api/v1/" + path + "?" + urlencode(dict(per_page=100, **params))
    for _ in range(100):
        u = httpx.URL(url)
        if not str(u).startswith(CANVAS + "/api/v1/"):
            raise ValueError("Unexpected pagination host")
        res = client.get(
            u, headers={"Authorization": "Bearer " + key}
        ).raise_for_status()
        items = res.json()
        if not isinstance(items, list):
            raise ValueError("Invalid Canvas response")
        yield from items
        url = res.links.get("next", {}).get("url")
        if not url:
            return
    raise ValueError("Too many pages")


def canvas_rows(client, key):
    for c in pages(
        client,
        "courses",
        key,
        dict(enrollment_state="active", enrollment_type="student"),
    ):
        cid = int(c["id"])
        for a in pages(
            client, f"courses/{cid}/assignments", key, {"include[]": "submission"}
        ):
            if a.get("published") is False:
                continue
            sub = a.get("submission") or {}
            due = a.get("due_at")
            yield dict(
                id=f"canvas-{cid}-{int(a['id'])}",
                course=(c.get("course_code") or c.get("name") or str(cid))[:60],
                title=a["name"][:240],
                due=int(datetime.fromisoformat(due.replace("Z", "+00:00")).timestamp())
                if due
                else None,
                source="Canvas",
                submitted=bool(
                    sub.get("submitted_at")
                    or sub.get("excused")
                    or sub.get("workflow_state")
                    in ("submitted", "graded", "pending_review")
                ),
                url=f"{CANVAS}/courses/{cid}/assignments/{int(a['id'])}",
            )


def fingerprint(value):
    return hashlib.sha256(value.encode()).hexdigest()[:24]


def calendar_rows(data, zone):
    cal = Calendar.from_ical(data)
    if cal.name != "VCALENDAR":
        raise ValueError("Expected VCALENDAR")
    for event in cal.walk("VEVENT"):
        if (
            event.get("STATUS") == "CANCELLED"
            or "DTSTART" not in event
            or "RRULE" in event
        ):
            continue
        start = event.decoded("DTSTART")
        if not isinstance(start, datetime):
            start = datetime.combine(start, clock(23, 59))
        if start.tzinfo is None:
            start = start.replace(tzinfo=ZoneInfo(zone))
        title = str(event.get("SUMMARY", "Calendar item"))
        course = "Calendar"
        if title.endswith("]") and "[" in title:
            title, course = title[:-1].rsplit("[", 1)
        uid = str(event["UID"]) + str(event.get("RECURRENCE-ID", ""))
        yield dict(
            id="feed-" + fingerprint(uid),
            title=title.strip()[:240],
            course=course[:60],
            due=int(start.timestamp()),
            source="Feed",
            submitted=False,
            url="",
        )


def source_id(s):
    if "canvas" in s["auth"]:
        return "API-" + fingerprint(CANVAS + s["auth"]["canvas"]["user"])
    feed = s.get("calendarUrl") or FEED
    return "feed-" + fingerprint(feed) if feed else ""


def checked_feed(url):
    # Only the configured school origin can be connected from the web form.
    url = url.replace("webcal://", "https://", 1)
    if (
        not valid_url(url)
        or not url.startswith(CANVAS + "/")
        or not urlparse(url).path.lower().endswith(".ics")
    ):
        raise ValueError("Invalid school calendar link")
    return url


def pull(source, zone, feed):
    with httpx.Client(timeout=15, trust_env=False) as client:
        if source.startswith("API-"):
            return list(canvas_rows(client, token("canvas")["access"]))
        with client.stream("GET", feed) as res:
            res.raise_for_status()
            data = bytearray()
            for chunk in res.iter_bytes():
                data.extend(chunk)
                if len(data) > 8_000_000:
                    raise ValueError("Calendar too large")
        return list(calendar_rows(bytes(data), zone))


def mail(rows, zone):
    gmail = token("gmail")
    msg = EmailMessage()
    msg["From"] = msg["To"] = gmail["email"]
    msg["Subject"] = f"Northweek · {len(rows)} study alert(s)"
    msg.set_content(digest(rows, zone))
    httpx.post(
        "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
        json={"raw": base64.urlsafe_b64encode(msg.as_bytes()).decode()},
        headers={"Authorization": "Bearer " + gmail["access"]},
        timeout=15,
        trust_env=False,
    ).raise_for_status()
