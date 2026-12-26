"""OAuth authorization-code clients, Canvas pagination, and limited iCalendar fallback."""

import base64
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import time
import uuid
from datetime import datetime
from datetime import time as clock
from email.message import EmailMessage
from urllib.parse import urlencode, urlparse
from zoneinfo import ZoneInfo

import httpx
import jwt
from icalendar import Calendar

from . import chatgpt
from .store import db, digest

ORIGIN = "http://127.0.0.1:8765"
CANVAS = (os.getenv("CANVAS_BASE") or "https://q.utoronto.ca").rstrip("/")
FEED = os.getenv("CALENDAR_FEED", "").strip().replace("webcal://", "https://", 1)
POLL = max(60, int(os.getenv("SYNC_SECONDS") or 60))
SCOPES = "url:GET|/api/v1/courses url:GET|/api/v1/courses/:course_id/assignments"
UPDATE_SCOPES = " ".join(
    [
        "url:GET|/api/v1/announcements",
        "url:GET|/api/v1/courses/:course_id/modules",
        "url:GET|/api/v1/courses/:course_id/modules/:module_id/items",
        "url:GET|/api/v1/courses/:course_id/pages",
    ]
)
COURSE_UPDATES = os.getenv("CANVAS_COURSE_UPDATES") == "1"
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


def config(provider, s=None):
    if provider == "gmail" and not os.getenv("GOOGLE_CLIENT_ID"):
        if s is None:
            with db() as local:
                return config(provider, local)
        if "googleClient" in s:
            return s["googleClient"]

    p = "GOOGLE" if provider == "gmail" else "CANVAS"
    return {
        "client_id": os.getenv(p + "_CLIENT_ID"),
        "client_secret": os.getenv(p + "_CLIENT_SECRET"),
    }


def enabled(provider):
    return all(config(provider).values())


def google_redirect(purpose, s=None):
    if s is None:
        with db() as data:
            return google_redirect(purpose, data)
    if not os.getenv("GOOGLE_CLIENT_ID") and s.get("googleDesktop"):
        return ORIGIN + "/"
    return ORIGIN + "/callback/" + purpose


def challenge(verifier):
    return (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .decode()
        .rstrip("=")
    )


def authorize(provider, state, verifier=None, redirect=None):
    params = dict(
        response_type="code",
        client_id=config(provider)["client_id"],
        redirect_uri=redirect or f"{ORIGIN}/callback/{provider}",
        state=state,
    )
    if provider == "gmail":
        url = "https://accounts.google.com/o/oauth2/v2/auth"
        params.update(
            scope="openid email https://www.googleapis.com/auth/gmail.send",
            code_challenge_method="S256",
            code_challenge=challenge(verifier),
            access_type="offline",
            prompt="consent",
        )
    else:
        url = CANVAS + "/login/oauth2/auth"
        params.update(scope=SCOPES + (" " + UPDATE_SCOPES if COURSE_UPDATES else ""))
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
            if (
                "https://www.googleapis.com/auth/gmail.send"
                not in obj.get("scope", "").split()
            ):
                raise ValueError("Send access missing")
            me = (
                client.get(
                    "https://openidconnect.googleapis.com/v1/userinfo",
                    headers={"Authorization": "Bearer " + token["access"]},
                )
                .raise_for_status()
                .json()
            )
            if me.get("email_verified") is not True or not me.get("email"):
                raise ValueError("Email not verified")
            token["email"] = me["email"]
        if provider == "canvas" and "code" in fields:
            token["courseUpdates"] = COURSE_UPDATES
            token["host"] = CANVAS
            token["user"] = str(obj["user"]["id"])
        return token


# Only the project author's single-user development process can exercise a
# manually issued credential. Distributed clients use Canvas OAuth or iCal.
QUERCUS = "https://q.utoronto.ca"
DEV = (
    os.getenv("NORTIVATION_QUERCUS_DEV", os.getenv("NORTHWEEK_QUERCUS_DEV")) == "1"
    and CANVAS == QUERCUS
)
KEYCHAIN_SERVICE = "Nortivation Quercus development"
LEGACY_SERVICE = "Northweek Quercus development"
_session = {}


def mac_vault():
    if sys.platform == "darwin":
        try:
            from keyring.backends.macOS import Keyring

            return Keyring()
        except Exception:
            return None
    return None


class DevelopmentPaused(Exception):
    pass


def dev_status(auth, stamp):
    if not auth.get("developer"):
        return None
    if not DEV or auth["host"] != QUERCUS:
        return "Paused"
    if stamp >= auth["expires"]:
        _session.pop(auth["slot"], None)
        return "Expired"
    if auth.get("rejected"):
        return "Rejected"
    if auth["slot"] not in _session and not auth.get("remember"):
        return "Session ended"
    return "Connected"


def keychain_service(auth):
    # Existing slots stay in their original service until replaced or disconnected.
    return KEYCHAIN_SERVICE if auth.get("vaultVersion") == 2 else LEGACY_SERVICE


def hold_dev(auth, value):
    if auth["remember"]:
        vault = mac_vault()
        if vault is None:
            raise RuntimeError("Keychain unavailable")
        auth["vaultVersion"] = 2
        vault.set_password(keychain_service(auth), auth["slot"], value)
    _session[auth["slot"]] = value


def forget_dev(auth):
    if not auth.get("developer"):
        return
    slot = auth["slot"]
    _session.pop(slot, None)
    if auth.get("remember"):
        vault = mac_vault()
        if vault is None:
            raise RuntimeError("Keychain unavailable")
        service = keychain_service(auth)
        if vault.get_password(service, slot) is not None:
            vault.delete_password(service, slot)


def dev_access(auth):
    status = dev_status(auth, int(time.time()))
    if status != "Connected":
        raise DevelopmentPaused(status)
    slot = auth["slot"]
    if slot not in _session:
        try:
            secret = mac_vault().get_password(keychain_service(auth), slot)
        except Exception:
            secret = None
        if not secret:
            raise DevelopmentPaused("Keychain unavailable")
        _session[slot] = secret
    return _session[slot]


class CourseRows(list):
    """One complete sync, including courses that have no published assignments."""

    def __init__(self, client, key):
        self.courses = []
        super().__init__(canvas_rows(client, key, self.courses))


def verify_developer(value):
    if not DEV or CANVAS != QUERCUS:
        raise DevelopmentPaused("Paused")
    with httpx.Client(timeout=15, trust_env=False, follow_redirects=False) as client:
        profile = (
            client.get(
                QUERCUS + "/api/v1/users/self/profile",
                headers={"Authorization": "Bearer " + value},
            )
            .raise_for_status()
            .json()
        )
        user = str(int(profile["id"]))
        return user, CourseRows(client, value)


def submission_status(sub):
    if not sub:
        return "Unknown"
    if sub.get("excused"):
        return "Excused"
    state = sub.get("workflow_state")
    if (
        sub.get("missing")
        and not sub.get("submitted_at")
        and state not in ("submitted", "pending_review")
    ):
        return "Missing"
    if state == "graded":
        return "Graded"
    if sub.get("submitted_at") or state in ("submitted", "pending_review"):
        return "Submitted"
    return "Not submitted" if state == "unsubmitted" else "Unknown"


def token(provider):
    with db() as s:
        old = s["auth"][provider].copy()
    if provider == "canvas" and old.get("developer"):
        return {"access": dev_access(old)}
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
    url = (
        CANVAS
        + "/api/v1/"
        + path
        + "?"
        + urlencode(dict(per_page=100, **params), doseq=True)
    )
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


def canvas_rows(client, key, courses=None):
    for c in pages(
        client,
        "courses",
        key,
        {
            "enrollment_state": "active",
            "enrollment_type": "student",
            "include[]": "term",
        },
    ):
        cid = int(c["id"])
        code = (c.get("course_code") or c.get("name") or str(cid)).strip()[:60] or str(
            cid
        )
        if courses is not None:
            # Active enrolment can outlive a teaching term. Keep the two sets of
            # dates separate, and continue to sync assignments for every course.
            term = c.get("term") or {}
            courses.append(
                dict(
                    id=cid,
                    code=code,
                    start=c.get("start_at"),
                    end=c.get("end_at"),
                    termStart=term.get("start_at"),
                    termEnd=term.get("end_at"),
                    termName=(term.get("name") or "")[:100],
                )
            )
        for a in pages(
            client, f"courses/{cid}/assignments", key, {"include[]": "submission"}
        ):
            if a.get("published") is False:
                continue
            sub = a.get("submission") or {}
            status = submission_status(sub)
            due = a.get("due_at")
            yield dict(
                id=f"canvas-{cid}-{int(a['id'])}",
                course=code,
                title=a["name"][:240],
                due=int(datetime.fromisoformat(due.replace("Z", "+00:00")).timestamp())
                if due
                else None,
                source="Canvas",
                submissionStatus=status,
                submitted=status in ("Excused", "Graded", "Submitted"),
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
            return CourseRows(client, token("canvas")["access"])
        with client.stream("GET", feed) as res:
            res.raise_for_status()
            data = bytearray()
            for chunk in res.iter_bytes():
                data.extend(chunk)
                if len(data) > 8_000_000:
                    raise ValueError("Calendar too large")
        return list(calendar_rows(bytes(data), zone))


# Run a fixed Mail adapter only after an explicit local opt-in. Data is JSON on
# stdin, never executable source or command-line arguments. No mailbox access.
APPLE_MAIL = r"""
ObjC.import("Foundation");
function run() {
  var data = $.NSFileHandle.fileHandleWithStandardInput.readDataToEndOfFile;
  var payload = JSON.parse(ObjC.unwrap($.NSString.alloc.initWithDataEncoding(data, $.NSUTF8StringEncoding)));
  var mail = Application("com.apple.mail");
  var addresses = [];
  mail.accounts().forEach(function(account) {
    if (!account.enabled()) return;
    var primary = account.emailAddresses()[0];
    if (primary && addresses.indexOf(primary) < 0) addresses.push(primary);
  });
  if (payload.list === true) return JSON.stringify(addresses);
  if (addresses.indexOf(payload.address) < 0) throw Error("Account unavailable");
  var note = mail.OutgoingMessage({
    subject: payload.subject, content: payload.body, visible: false,
    sender: payload.address
  });
  mail.outgoingMessages.push(note);
  note.toRecipients.push(mail.ToRecipient({address: payload.address}));
  if (note.send() === false) throw Error("Mail did not accept this message");
  return "queued";
}
"""


def apple_available():
    return sys.platform == "darwin" and os.path.isfile("/usr/bin/osascript")


def run_mail_script(data):
    if not apple_available():
        raise RuntimeError("Apple Mail unavailable")
    result = subprocess.run(
        ["/usr/bin/osascript", "-l", "JavaScript", "-e", APPLE_MAIL],
        input=json.dumps(data),
        encoding="utf-8",
        capture_output=True,
        check=True,
        timeout=45,
        env={"PATH": "/usr/bin:/bin", "LANG": "en_US.UTF-8"},
    )
    return result.stdout.strip()


def single_address(address):
    return (
        isinstance(address, str)
        and len(address) <= 254
        and bool(re.fullmatch(r"[\w.+%-]+@[\w.-]+\.[a-zA-Z]{2,}", address, re.ASCII))
    )


def mail_accounts():
    addresses = json.loads(run_mail_script({"list": True}))
    if not isinstance(addresses, list):
        raise ValueError("Unexpected account list")
    return [address for address in addresses if single_address(address)]


def mail(rows, zone, apple=None):
    subject = (
        f"Nortivation · {len(rows)} study alert(s)"
        if rows
        else "Nortivation · Test reminder"
    )
    body = (
        digest(rows, zone)
        if rows
        else "Your study reminders will arrive here. Keep Nortivation running to receive them."
    )
    if apple is not None:
        address = apple["email"]
        if (
            not single_address(address)
            or run_mail_script(dict(address=address, subject=subject, body=body))
            != "queued"
        ):
            raise ValueError("Check Apple Mail")
        return
    gmail = token("gmail")
    msg = EmailMessage()
    msg["From"] = msg["To"] = gmail["email"]
    msg["Subject"] = subject
    msg.set_content(body)
    httpx.post(
        "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
        json={"raw": base64.urlsafe_b64encode(msg.as_bytes()).decode()},
        headers={"Authorization": "Bearer " + gmail["access"]},
        timeout=15,
        trust_env=False,
    ).raise_for_status()


# Identity and plan access are independent grants.
ISSUER = "https://auth.openai.com"
RESOURCE = "https://api.openai.com/v1"
DYNAMIC = "dynamic_agent_client"
KEYS = jwt.PyJWKClient(ISSUER + "/.well-known/jwks.json", timeout=8)


def begin_login(provider, state, s, plan=False):
    verifier = secrets.token_urlsafe(48)
    nonce = secrets.token_urlsafe(24)
    params = dict(
        response_type="code",
        state=state,
        nonce=nonce,
        code_challenge_method="S256",
        code_challenge=challenge(verifier),
    )
    if provider == "chatgpt":
        url = ISSUER + "/api/accounts/authorize"
        reg = s.get("registration", {})
        params.update(
            client_id=reg.get("id", DYNAMIC),
            ext_agent_host_id=s.setdefault("installation", uuid.uuid4().urn),
            redirect_uri=ORIGIN + "/auth/callback",
            scope="openid profile email" + (" " + chatgpt.GRANT if plan else ""),
            resource=RESOURCE,
        )
        if not reg:
            params["agent_name_hint"] = "Nortivation"
        if plan and reg and not chatgpt.status(s)["active"]:
            params["prompt"] = "consent"
    else:
        url = "https://accounts.google.com/o/oauth2/v2/auth"
        params.update(
            client_id=config("gmail", s)["client_id"],
            redirect_uri=google_redirect("google", s),
            scope="openid email",
            prompt="select_account",
        )
    return url + "?" + urlencode(params), dict(
        verifier=verifier,
        nonce=nonce,
        id=params["client_id"],
        plan=plan,
        redirect=params["redirect_uri"],
    )


def finish_login(provider, attempt, code, issued):
    cid = attempt["id"]
    form = dict(
        grant_type="authorization_code",
        code=code,
        code_verifier=attempt["verifier"],
        redirect_uri=attempt["redirect"],
    )
    if provider == "chatgpt":
        if cid == DYNAMIC:
            if not issued or issued == DYNAMIC or len(issued) > 512:
                raise ValueError("Missing registration")
            cid = issued
        elif issued and cid != issued:
            raise ValueError("Unexpected registration")
        url = ISSUER + "/api/accounts/oauth/token"
        form.update(client_id=cid, resource=RESOURCE)
    else:
        url = GOOGLE
        form.update(config("gmail"))
        if cid != form["client_id"]:
            raise ValueError("Configuration changed")
    with httpx.Client(timeout=15, trust_env=False) as client:
        token = client.post(url, data=form).raise_for_status().json()
        if provider == "chatgpt":
            raw = token["id_token"]
            key = KEYS.get_signing_key_from_jwt(raw)
            info = jwt.decode(
                raw,
                key.key,
                algorithms=["RS256", "ES256"],
                issuer=ISSUER,
                audience=cid,
                options={"require": ["exp", "iss", "sub", "aud", "nonce"]},
            )
            if info["nonce"] != attempt["nonce"] or info.get("azp", cid) != cid:
                raise ValueError("Invalid identity")
        else:
            info = (
                client.get(
                    "https://openidconnect.googleapis.com/v1/userinfo",
                    headers={"Authorization": "Bearer " + token["access_token"]},
                )
                .raise_for_status()
                .json()
            )
            if info.get("email_verified") is not True:
                raise ValueError("Unverified account")
    if not info.get("sub"):
        raise ValueError("Missing subject")
    with chatgpt.guard, db() as s:
        if provider == "chatgpt":
            reg = dict(id=cid, sub=info["sub"])
            if attempt["id"] != DYNAMIC and s.get("registration") != reg:
                raise ValueError("Account changed")
            s["registration"] = reg
        old = chatgpt.detach(s)
        if provider == "chatgpt" and attempt.get("plan") and chatgpt.granted(token):
            chatgpt.connect(s, token, reg)
        s["identity"] = dict(
            provider="ChatGPT" if provider == "chatgpt" else "Google",
            label=info.get("email") or info.get("name") or "Connected",
        )
    chatgpt.retire(old)
