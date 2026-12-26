"""Offline end-to-end coverage for plan access, study tools and automatic updates."""

import json
import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

import httpx
from fastapi import HTTPException
from fastapi.testclient import TestClient

from nortivation import app, chatgpt, coach, insights, planner, store
from nortivation import connections as conn

MON = "2027-01-11"
NOW = datetime(2027, 1, 11, 8, tzinfo=ZoneInfo("America/Toronto"))
COURSE = dict(id=15, code="ABC100H1 S", termName="Winter 2027")


def task(key="m", **kw):
    item = dict(
        id=key,
        course="ABC100",
        title="Test prep",
        due=None,
        done=False,
        source="local",
        block=None,
        week=MON,
        estimatedHours=None,
        priority="Normal",
    )
    return dict(item, **kw)


def school(s):
    s["term"] = dict(
        name="Winter",
        start="2027-01-04",
        end="2027-04-30",
        skip=[],
        meetings=[
            dict(
                code="ABC100",
                section="LEC0101",
                room="B",
                start="10:00",
                end="11:00",
                day=0,
                repeat=1,
            )
        ],
    )
    s["auth"]["canvas"] = dict(user="mock", courseUpdates=True)
    s["canvasCourses"] = [COURSE]
    note = dict(
        id="tip",
        excerpt="Bring a pen. See https://example.org/welcome",
        title="Lab prep",
        course=COURSE["code"],
        day=MON,
        source="Announcement",
        posted="2027-01-10",
        url="https://example.org/test",
        links=[dict(day=MON, index=0)],
        review=False,
        kind="Prepare",
        reason="Updated",
    )
    s["courseNotices"] = {
        "15:a": dict(
            items=[note],
            offering=COURSE,
            course=COURSE["code"],
            source="Announcement",
            error="",
            clipped=False,
            checked=int(time.time()),
        )
    }


def connect(s, **token):
    reg = s["registration"] = dict(id="issued", sub="abc")
    s["identity"] = dict(provider="ChatGPT", label="Demo")
    auth = dict(access_token="fictional-access", scope=chatgpt.GRANT, expires_in=3600)
    chatgpt.connect(s, dict(auth, **token), reg)
    return s["aiSession"]


def transport(fake):
    c = httpx.Client(transport=httpx.MockTransport(fake))
    return patch.object(chatgpt.httpx, "Client", return_value=c)


class Assistant(unittest.TestCase):
    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(store, "HOME", Path(home)))
        self.enterContext(patch.object(coach, "local_now", return_value=NOW))
        self.client = TestClient(
            app.app,
            base_url=conn.ORIGIN,
            headers={"X-Nortivation": "1", "Origin": conn.ORIGIN},
        )
        self.addCleanup(self.client.close)
        self.addCleanup(app.attempts.clear)

    def post(self, path, **body):
        return self.client.post("/api/coach/" + path, json=body)

    def test_new_user_local_without_accounts(self):
        o = self.client.get("/api/coach").json()
        self.assertEqual(o["picks"], [])
        self.assertIsNone(o["grades"]["projected"])
        self.assertFalse(self.client.get("/api/state").json()["ai"]["active"])
        self.assertEqual(self.post("settings", email=True).status_code, 409)
        self.assertEqual(self.post("settings", monitor=True).status_code, 409)
        with patch.object(chatgpt, "ask") as ask:
            coach.monitor_once()
            ask.assert_not_called()

    def test_identity_and_grant_are_distinct(self):
        def login(plan):
            u = self.client.post("/api/login/chatgpt?plan=" + str(plan).lower()).json()[
                "url"
            ]
            return {k: v[0] for k, v in parse_qs(urlparse(u).query).items()}

        self.assertNotIn(chatgpt.PLAN, login(False)["scope"])
        self.assertEqual(
            self.client.post(
                "/api/login/chatgpt?plan=true",
                headers={"Origin": "https://example.org"},
            ).status_code,
            403,
        )
        with (
            patch.object(conn.httpx, "Client") as c,
            patch.object(conn.KEYS, "get_signing_key_from_jwt"),
            patch.object(conn.jwt, "decode") as decode,
        ):
            for i, granted in enumerate([False, True]):
                params = login(True)
                self.assertIn(chatgpt.PLAN, params["scope"])
                if i:
                    self.assertEqual(params["client_id"], "issued")
                    self.assertEqual(params["prompt"], "consent")
                decode.return_value = dict(sub="abc", nonce=params["nonce"])
                c.return_value.__enter__.return_value.post.return_value.raise_for_status.return_value.json.return_value = dict(
                    id_token="fictional-id",
                    access_token="fictional-access",
                    scope=chatgpt.GRANT if granted else "openid",
                    expires_in=900,
                )
                result = self.client.get(
                    "/auth/callback",
                    params=dict(state=params["state"], code="ok", client_id="issued"),
                    follow_redirects=False,
                )
                self.assertEqual(result.headers["location"], "/#connected")
                state = self.client.get("/api/state").json()
                self.assertEqual(state["identity"]["provider"], "ChatGPT")
                self.assertEqual(state["ai"]["active"], granted)
                self.assertNotIn("fictional-", str(state))

    def test_rotation_response_signout(self):
        with store.db() as s:
            key = connect(s, expires_in=1, refresh_token="initial")
        path = chatgpt.file_for(key)
        if os.name == "posix":
            self.assertFalse(path.stat().st_mode & 0o077)

        def fake(req):
            url = str(req.url)
            if url.endswith("/token"):
                self.assertIn(b"refresh_token=initial", req.content)
                self.assertIn(b"client_id=issued", req.content)
                return httpx.Response(
                    200,
                    json=dict(
                        access_token="renewal", refresh_token="rotated", expires_in=1800
                    ),
                )
            if url.endswith("openid-configuration"):
                return httpx.Response(
                    200, json=dict(revocation_endpoint=chatgpt.AUTH + "/revoke")
                )
            if url.endswith("/revoke"):
                self.assertEqual(
                    parse_qs(req.content.decode()),
                    dict(
                        token=["rotated"],
                        token_type_hint=["refresh_token"],
                        client_id=["issued"],
                    ),
                )
                return httpx.Response(200)
            self.assertEqual(req.headers["Authorization"], "Bearer renewal")
            if url.endswith("/models"):
                return httpx.Response(
                    200,
                    json={
                        "models": [
                            dict(visibility="hidden", slug="private"),
                            dict(
                                visibility="list",
                                slug="available",
                                display_name="My model",
                            ),
                        ]
                    },
                )
            self.assertEqual(url, chatgpt.BASE + "/responses")
            data = json.loads(req.content)
            self.assertFalse(data["store"])
            self.assertTrue(data["stream"])
            self.assertNotIn("tools", data)
            self.assertEqual(data["model"], "available")
            return httpx.Response(
                200,
                text='data: {"type":"response.output_text.delta","delta":"Study"}\n\ndata: {"type":"response.completed"}\n',
            )

        with transport(fake):
            self.assertEqual(chatgpt.ask("Hello", key), "Study")
        self.assertNotIn(b"rotated", (store.HOME / "planner.sqlite3").read_bytes())
        with transport(fake):
            self.assertTrue(self.client.post("/api/signout").json()["revoked"])
        self.assertFalse(path.exists())
        with store.db() as s:
            self.assertFalse(chatgpt.status(s)["active"])

    def test_incomplete_or_refused(self):
        with self.assertRaises(HTTPException):
            chatgpt.read_stream(
                httpx.Response(
                    200,
                    text='data: {"type":"response.output_text.delta","delta":"Partial"}\n',
                )
            )
        with store.db() as s:
            key = connect(s)
            s["coachSettings"] = dict(monitor=True)
        for status in (429, 403):
            with (
                transport(lambda r, status=status: httpx.Response(status)),
                self.assertRaises(HTTPException) as err,
            ):
                chatgpt.ask("hello", key)
            self.assertEqual(err.exception.status_code, status)
        with store.db() as s:
            self.assertFalse(s["coachSettings"]["monitor"])
            self.assertFalse(chatgpt.status(s)["active"])

    def test_prompt_review_session_and_context(self):
        with store.db() as s:
            school(s)
            connect(s)
            s["tasks"] = {
                "m": task(title="Private task"),
                "canvas-22-3": task(
                    "canvas-22-3",
                    title="Fall only",
                    source="Canvas",
                    weekPicks={MON: True},
                ),
            }
            s["coachSettings"] = dict(preferences="Study after lunch")
        data = dict(mode="ask", text="When? https://example.org/xyz user@example.org")
        with patch.object(chatgpt, "ask", return_value="One step") as ask:
            safe = self.post("help", **data).json()
            self.assertNotIn("Private task", safe["prompt"])
            self.assertNotIn("example.org", safe["prompt"])
            self.assertNotIn("lunch", safe["prompt"])
            data.update(context=True, preferences=True)
            full = self.post("help", **data).json()
            self.assertIn("Private task", full["prompt"])
            self.assertNotIn("Fall only", full["prompt"])
            self.assertIn("lunch", full["prompt"])
            self.assertEqual(
                self.post("help", **data, send=True, review=safe["review"]).status_code,
                409,
            )
            ask.assert_not_called()
            self.assertEqual(
                self.post("help", **data, send=True, review=full["review"]).json()[
                    "summary"
                ],
                "One step",
            )
            self.client.post("/api/signout")
            self.assertEqual(
                self.post("help", **data, send=True, review=full["review"]).status_code,
                409,
            )
            ask.assert_called_once()

    def test_syllabus_and_timetable_are_drafts(self):
        d = coach.Help(mode="syllabus", text="A quiz worth 15% in March.")
        events = [
            dict(name="Quiz", weight=15, due="2027-03-01", quote="quiz worth 15%"),
            dict(name="Project", quote="nonexistent"),
        ]
        result = coach.result_for(json.dumps(dict(summary="Quiz", events=events)), d)
        self.assertEqual(len(result.events), 1)
        self.assertIsNone(result.events[0].due)
        state = store.fresh()
        school(state)
        draft = coach.result_for(
            json.dumps(state["term"]), coach.Help(mode="timetable", text="Time")
        )
        self.assertEqual(draft.meetings[0].code, "ABC100")
        self.assertFalse(self.client.get("/api/state").json()["term"])

    def test_deck_crud_and_progress(self):
        deck = self.post(
            "decks", name="Review", summary="Test", cards=[dict(front="A", back="B")]
        ).json()
        self.post("decks/" + deck, marked=[0, 0, 6, -1])
        self.assertEqual(
            self.client.get("/api/coach/decks").json()[deck]["marked"], [0]
        )
        self.post("decks/" + deck, delete=True)
        self.assertEqual(self.client.get("/api/coach/decks").json(), {})

    def test_exam_preview_repeat_and_dates(self):
        form = dict(
            course="ABC100", title="Midterm", day="2027-01-19", days=7, minutes=45
        )
        preview = self.post("exam", **form).json()
        self.assertEqual(len(preview), 4)
        self.assertEqual(self.client.get("/api/state").json()["tasks"], {})
        self.post("exam", **form, apply=True)
        self.assertTrue(
            all(r["exists"] for r in self.post("exam", **form, apply=True).json())
        )
        items = self.client.get("/api/state").json()["tasks"]
        self.assertEqual(len(items), 4)
        self.assertTrue(all(t["estimatedHours"] == 0.75 for t in items.values()))
        self.assertEqual(self.post("exam", **dict(form, day=MON)).status_code, 422)

    def test_projection_weighted_credits_and_unreachable_goal(self):
        line = dict(
            course="ABC100", current=80, assessed=50, expected=90, target=85, credits=1
        )
        low = dict(line, course="ABC101", current=70, assessed=100, credits=3)
        result = self.post("grades", courses=[line, low]).json()
        self.assertEqual(result["projected"], 3.025)
        first, last = result["courses"]
        self.assertEqual(first["need"], 90)
        self.assertEqual(last["risk"], "Above maximum")
        self.assertIsNone(last["need"])
        self.assertEqual(self.post("grades", courses=[line, line]).status_code, 422)
        with store.db() as s:
            school(s)
            self.assertFalse(insights.grades(s)["courses"])

    def test_focus_estimate_and_budget(self):
        with store.db() as s:
            s["tasks"] = {"m": task(), "p": task("p", done=True)}
            s["focus"]["history"] = [
                dict(
                    id="one",
                    task="p",
                    since=int((NOW - timedelta(minutes=30)).timestamp() * 1000),
                    duration=25 * 60000,
                )
            ]
            result = insights.overview(s, NOW)
            self.assertEqual(result["today"], 25)
            self.assertEqual(result["picks"][0]["estimate"], 25)
            self.assertEqual(result["quick"], "m")
            s["coachSettings"] = dict(adaptive=True)
            plan = insights.week_plan(s, NOW.date(), insights.DEFAULT_LIMITS, NOW)
            self.assertEqual(
                sum(
                    planner.minutes_at(b["end"]) - planner.minutes_at(b["start"])
                    for b in plan["slots"]
                ),
                25,
            )
            self.assertIsNone(s["tasks"]["m"]["estimatedHours"])
            s["weekLimits"] = dict(insights.DEFAULT_LIMITS, daily=[0] * 7)
            self.assertIsNone(insights.free_slot(s, NOW))

    def test_partial_slot_and_manual_booking(self):
        with store.db() as s:
            school(s)
            s["tasks"] = {"m": task(block=dict(day=MON, start="08:00", end="09:10"))}
            self.assertEqual(
                insights.free_slot(s, NOW), dict(start="09:25", minutes=35)
            )
            self.assertEqual(
                insights.free_slot(s, NOW.replace(hour=9, minute=55)),
                dict(start="11:00", minutes=50),
            )

    def test_retime_idle_plans_only_and_preserve_elapsed(self):
        with store.db() as s:
            school(s)
            s["tasks"] = {"m": task(estimatedHours=1)}
            insights.retime(s, NOW)
            self.assertNotIn("weekPlans", s)
            prior = dict(task="m", day=MON, start="07:00", end="07:55")
            s["weekPlans"] = {
                MON: dict(slots=[prior], missing=[], limits=insights.DEFAULT_LIMITS)
            }
            s["focus"]["active"] = {"task": "m", "since": None}
            insights.retime(s, NOW)
            self.assertNotIn("lastRetime", s)
            s["focus"]["active"] = None
            insights.retime(s, NOW)
            slots = s["weekPlans"][MON]["slots"]
            self.assertIn(prior, slots)
            self.assertGreater(len(slots), 1)
            self.assertTrue(
                all(
                    b["day"] != MON or b["start"] >= "11:00" or b["end"] <= "10:00"
                    for b in slots
                )
            )
            insights.retime(s, NOW)
            self.assertEqual(s["weekPlans"][MON]["slots"], slots)

    def test_reports_once_email_off_then_on(self):
        with store.db() as s:
            s["auth"]["gmail"] = dict(email="student@example.org")
            s["coachSettings"] = dict(morning=True, weekly=True)
            insights.reports(s, NOW)
            insights.reports(s, NOW + timedelta(hours=1))
            self.assertEqual(len(s["alerts"]), 1)
            self.assertEqual(s["pending"], [])
            s["coachSettings"]["email"] = True
            sunday = (NOW + timedelta(days=6)).replace(hour=17)
            insights.reports(s, sunday)
            self.assertEqual([r["report"] for r in s["pending"]], ["weekly"])
            s["coachSettings"]["email"] = False
            store.reminders(s, int(sunday.timestamp()))
            self.assertFalse(s["pending"])

    def automatic(self):
        with store.db() as s:
            school(s)
            connect(s)
        self.assertEqual(self.post("settings", monitor=True, daily=1).status_code, 200)

    def response(self, msg, key, confirm):
        with store.db() as s:
            self.assertEqual(s["aiSession"], key)
            confirm(s)
        self.assertIn("Bring a pen", msg)
        self.assertNotIn("example.org", msg)
        self.assertNotIn("ABC100", msg)
        return json.dumps(
            dict(
                items=[
                    dict(
                        source=0,
                        field="bring",
                        detail="Bring a pen",
                        quote="Bring a pen",
                    ),
                    dict(
                        source=0,
                        field="changes",
                        detail="Lecture cancelled",
                        quote="Cancelled",
                    ),
                ]
            )
        )

    def test_automatic_consent_quotes_quota_and_scope(self):
        self.automatic()
        with patch.object(chatgpt, "ask", side_effect=self.response) as ask:
            coach.monitor_once()
            with store.db() as s:
                self.assertEqual(len(s["autoNotes"]["tip"]), 1)
                self.assertFalse(s["tasks"])
                self.assertEqual(coach.snapshot(s)["count"], 1)
                s["aiUsage"]["next"] = 0
                s["courseNotices"]["15:a"]["items"][0]["id"] = "second"
            coach.monitor_once()
            ask.assert_called_once()
            with store.db() as s:
                s["term"]["start"] = "2027-01-05"
                self.assertFalse(coach.snapshot(s)["monitoring"])
            coach.monitor_once()
            with store.db() as s:
                self.assertFalse(coach.snapshot(s)["settings"]["monitor"])
                self.assertFalse(coach.snapshot(s)["notes"])

    def test_stale_ambiguous_inactive_and_previous_term(self):
        self.automatic()
        with store.db() as s:
            record = s["courseNotices"]["15:a"]
            self.assertEqual(list(coach.candidates(s, NOW)), ["tip"])
            record["checked"] = 0
            self.assertFalse(coach.candidates(s, NOW))
            record["checked"] = int(time.time())
            record["items"][0]["review"] = True
            self.assertFalse(coach.candidates(s, NOW))
            record["items"][0]["review"] = False
            record["offering"] = dict(COURSE, termName="Fall 2026")
            self.assertFalse(coach.candidates(s, NOW))
            s["tasks"] = {
                "canvas-16-2": task(
                    "canvas-16-2", source="Canvas", weekPicks={MON: True}
                )
            }
            self.assertFalse(insights.overview(s, NOW)["picks"])
            self.assertFalse(planner.data(s, NOW)[1])

    def test_cancelled_in_flight_result_discarded(self):
        self.automatic()

        def answer(*args):
            raw = self.response(*args)
            self.post("settings", monitor=False)
            return raw

        with patch.object(chatgpt, "ask", side_effect=answer) as ask:
            coach.monitor_once()
            ask.assert_called_once()
        with store.db() as s:
            self.assertFalse(s.get("autoNotes"))
            self.assertFalse(coach.snapshot(s)["monitoring"])
