"""Run offline. Fake all service boundaries, use a throwaway database."""

import base64
import io
import tempfile
import unittest
from datetime import datetime, timezone
from email import message_from_bytes
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlparse

import httpx
from fastapi.testclient import TestClient
from icalendar import Calendar
from reportlab.pdfgen import canvas

from northweek import app as server
from northweek import connections as c
from northweek import planner, store
from northweek import timetable as tt

NOW = 1800000000
WINDOW = 72 * 3600


def task(id, due=None, submitted=False):
    return dict(
        id=str(id),
        title="Sensitive title",
        course="Private",
        source="Canvas",
        url="",
        submitted=submitted,
        due=due,
    )


class Data(unittest.TestCase):
    def test_pdf(self):
        f = io.BytesIO()
        doc = canvas.Canvas(f)
        for i, name in enumerate(tt.DAYS):
            doc.drawCentredString(60 + i * 80, 800, name)
        for x, lines in [
            (30, ["ABC101H1 S", "LEC 0102", "11:00 - 1:00", "AA 120"]),
            (
                510,
                [
                    "XYZ404Y1 Y",
                    "PRA 0101",
                    "(Alternating Weeks)",
                    "2:00 - 4:00",
                    "BB 202",
                ],
            ),
        ]:
            for i, line in enumerate(lines):
                doc.drawString(x, 760 - 15 * i, line)
        doc.drawString(30, 200, "Student: Synthetic Person")
        doc.save()
        result = tt.parse_pdf(f.getvalue())
        a, b = result["meetings"]
        self.assertEqual(a["end"], "13:00")
        self.assertEqual((b["day"], b["repeat"], b["room"]), (6, 0, "BB 202"))
        self.assertNotIn("Synthetic", str(result))

    def test_csv_and_dst(self):
        rows = tt.parse_csv((store.ROOT / "examples/timetable.csv").read_bytes())[
            "meetings"
        ]
        s = store.fresh()
        s["term"] = dict(
            name="Test",
            start="2027-03-08",
            end="2027-03-28",
            meetings=rows,
            skip=["2027-03-17"],
        )
        events = list(tt.occurrences(s["term"]))
        self.assertEqual(len(events), 7)
        self.assertEqual([d.day for d, m in events if m["day"] == 5], [13, 27])
        cal = Calendar.from_ical(tt.export(s))
        self.assertEqual(
            [
                e.decoded("DTSTART").hour
                for e in cal.walk("VEVENT")
                if "LEC" in str(e["SUMMARY"])
            ],
            [14, 13, 13],
        )

    def test_outbox(self):
        s = store.fresh()
        s["auth"]["gmail"] = {}
        store.reconcile(s, [task(1, NOW + WINDOW + 1)], "school", NOW)
        self.assertFalse(s["alerts"])
        store.reminders(s, NOW + 1)
        store.reminders(s, NOW + 10)
        self.assertEqual(len(s["pending"]), 1)
        store.reconcile(
            s, [task(1, NOW + WINDOW + 1, True), task(2)], "school", NOW + 20
        )
        self.assertEqual([a["kind"] for a in s["pending"]], ["New item"])
        for _ in range(2):
            store.reconcile(s, [task(2, NOW + WINDOW + 100)], "school", NOW + 30)
        self.assertEqual(len(s["alerts"]), 3)
        self.assertEqual(s["pending"][0]["kind"], "Deadline changed")
        store.reminders(s, NOW + WINDOW + 101)
        self.assertFalse(s["pending"])

    def test_missed_window(self):
        s = store.fresh()
        store.reconcile(
            s, [task(1, NOW + 30), task(2, NOW - 1), task(3, NOW + 30, True)], "x", NOW
        )
        self.assertEqual([a["task"] for a in s["alerts"]], ["1"])

    def test_calendar_feed(self):
        raw = b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:123\r\nSUMMARY:Essay [ENG]\r\nDTSTART:20270101T200000Z\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
        row = list(c.calendar_rows(raw, "America/Toronto"))[0]
        self.assertEqual(row["course"], "ENG")
        self.assertEqual(
            row["due"], int(datetime(2027, 1, 1, 20, tzinfo=timezone.utc).timestamp())
        )
        with self.assertRaises(ValueError):
            c.checked_feed("https://bad.example/other.ics")
        self.assertEqual(c.checked_feed(c.CANVAS + "/user.ics"), c.CANVAS + "/user.ics")

    def test_canvas_paging(self):
        def mock(req):
            self.assertEqual(req.headers["authorization"], "Bearer DUMMY")
            if req.url.path.endswith("/courses"):
                return httpx.Response(200, json=[{"id": 42, "course_code": "ART"}])
            if "page" in req.url.params:
                return httpx.Response(
                    200,
                    json=[
                        {
                            "id": 2,
                            "name": "Task",
                            "submission": {"workflow_state": "submitted"},
                        }
                    ],
                )
            return httpx.Response(
                200,
                json=[{"id": 1, "name": "Essay"}, {"id": 3, "published": False}],
                headers={
                    "Link": f'<{c.CANVAS}/api/v1/courses/42/assignments?page=2>; rel="next"'
                },
            )

        with httpx.Client(transport=httpx.MockTransport(mock)) as client:
            rows = list(c.canvas_rows(client, "DUMMY"))
        self.assertEqual([r["submitted"] for r in rows], [False, True])

    def test_no_cross_host_pagination(self):
        def mock(req):
            return httpx.Response(
                200, json=[], headers={"link": '<https://bad.example/>; rel="next"'}
            )

        with (
            httpx.Client(transport=httpx.MockTransport(mock)) as client,
            self.assertRaises(ValueError),
        ):
            list(c.pages(client, "courses", "DUMMY", {}))

    def test_gmail(self):
        s = store.fresh()
        store.reconcile(s, [task(1, NOW + 30)], "x", NOW)
        with (
            patch.object(
                c, "token", return_value={"access": "test", "email": "me@example.org"}
            ),
            patch.object(httpx, "post") as post,
        ):
            c.mail(s["alerts"], s["zone"])
            msg = message_from_bytes(
                base64.urlsafe_b64decode(post.call_args.kwargs["json"]["raw"])
            )
            self.assertEqual(msg["To"], msg["From"])
            self.assertEqual(msg["To"], "me@example.org")
            self.assertNotIn("Cc", msg)

    def test_plan_redaction(self):
        s = store.fresh()
        store.reconcile(s, [task(1, NOW + 30)], "x", NOW)
        with (
            patch.object(planner.shutil, "which", return_value="/mock/codex"),
            patch.object(planner.subprocess, "run") as run,
        ):
            run.side_effect = [
                MagicMock(stderr="Logged in using ChatGPT", stdout=""),
                MagicMock(stdout="Sample plan"),
            ]
            result = planner.study(s, 90)
            self.assertEqual(result["titles"], ["Sensitive title"])
            prompt = run.call_args.kwargs["input"]
            self.assertNotIn("Sensitive", prompt)
            self.assertNotIn("Private", prompt)
            self.assertIn("read-only", run.call_args.args[0])


class API(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(store, "HOME", Path(tmp.name)))
        self.enterContext(patch.object(c, "FEED", ""))
        self.client = TestClient(
            server.app, base_url=c.ORIGIN, headers={"X-Northweek": "1"}
        )

    def test_task_roundtrip(self):
        res = self.client.post(
            "/api/tasks", json={"title": "Test", "due": "2027-03-14T02:15"}
        )
        self.assertEqual(res.status_code, 422)
        self.assertEqual(
            self.client.post("/api/tasks", json={"title": "Test"}).status_code, 200
        )
        key = next(iter(self.client.get("/api/state").json()["tasks"]))
        self.client.post(f"/api/tasks/{key}/done")
        self.assertTrue(self.client.get("/api/state").json()["tasks"][key]["done"])
        self.client.post(f"/api/tasks/{key}/delete")
        self.assertFalse(self.client.get("/api/state").json()["tasks"])

    def test_failed_sync(self):
        with store.db() as s:
            s["calendarUrl"] = c.CANVAS + "/user.ics"
            store.reconcile(s, [task(1)], c.source_id(s), NOW)
        with patch.object(c, "pull", side_effect=ValueError("secret")):
            server.sync()
        res = self.client.get("/api/state")
        self.assertNotIn("secret", res.text)
        self.assertNotIn("user.ics", res.text)
        self.assertTrue(res.json()["error"])
        self.assertTrue(res.json()["tasks"])

    def test_oauth(self):
        with patch.object(c, "enabled", return_value=True):
            self.client.post("/api/connect/gmail")
        state = server.flows["gmail"][0]
        with patch.object(
            c,
            "exchange",
            return_value=dict(email="me@example.org", refresh="hidden-token"),
        ) as exchange:
            self.client.get(
                "/callback/gmail?state=fake&code=123", follow_redirects=False
            )
            exchange.assert_not_called()
            self.client.get(
                "/callback/gmail?state=" + state + "&code=123", follow_redirects=False
            )
            self.client.get(
                "/callback/gmail?state=" + state + "&code=123", follow_redirects=False
            )
            exchange.assert_called_once()
        data = self.client.get("/api/state")
        self.assertNotIn("hidden-token", data.text)
        self.assertEqual(data.json()["gmail"], "me@example.org")
        self.client.post("/api/disconnect/gmail")
        self.assertIsNone(self.client.get("/api/state").json()["gmail"])

    def test_desktop_client_routes_back_to_signin_then_gmail(self):
        with patch.dict(
            c.os.environ, {"GOOGLE_CLIENT_ID": "", "GOOGLE_CLIENT_SECRET": ""}
        ):
            bad = self.client.post(
                "/api/google-client", json={"client_secret": "private-invalid"}
            )
            self.assertEqual(bad.status_code, 422)
            self.assertNotIn("private-invalid", bad.text)
            self.client.post(
                "/api/google-client",
                json={
                    "client_id": "test.apps.googleusercontent.com",
                    "client_secret": "private-test-only",
                    "desktop": True,
                },
            ).raise_for_status()
            self.assertTrue(self.snapshot()["localGoogle"])
            self.assertNotIn("private-test-only", str(self.snapshot()))
            login_url = self.client.post("/api/login/google").json()["url"]
            identity = parse_qs(urlparse(login_url).query)
            self.assertEqual(identity["redirect_uri"], [c.ORIGIN + "/"])
            self.assertNotIn("gmail", identity["scope"][0])
            self.assertNotIn("private-test-only", login_url)
            with patch.object(c, "finish_login") as login:
                self.client.get(
                    "/",
                    params={"state": identity["state"][0], "code": "abc"},
                    follow_redirects=False,
                )
                login.assert_called_once()
                self.assertEqual(login.call_args.args[0], "google")
            url = self.client.post("/api/connect/gmail").json()["url"]
            q = parse_qs(urlparse(url).query)
            self.assertIn("gmail.send", q["scope"][0])
            self.assertNotIn("readonly", q["scope"][0])
            self.assertEqual(q["redirect_uri"], [c.ORIGIN + "/"])
            self.assertEqual(q["code_challenge_method"], ["S256"])
            self.assertNotIn("private-test-only", url)
            params = {"state": q["state"][0], "code": "local-test"}
            with patch.object(
                c,
                "exchange",
                return_value=dict(email="me@example.org", refresh="private-refresh"),
            ) as exchange:
                self.client.get(
                    "/", params={**params, "state": "bad"}, follow_redirects=False
                )
                exchange.assert_not_called()
                res = self.client.get("/", params=params, follow_redirects=False)
                self.assertEqual(res.headers["location"], "/#connected")
                self.client.get("/", params=params, follow_redirects=False)
                exchange.assert_called_once()
                args = exchange.call_args.kwargs
                self.assertEqual(
                    c.challenge(args["code_verifier"]), q["code_challenge"][0]
                )
                self.assertEqual(args["redirect_uri"], q["redirect_uri"][0])
            self.assertIsNone(self.snapshot()["identity"])
            self.assertEqual(self.snapshot()["gmail"], "me@example.org")
            self.assertEqual(
                self.client.post("/api/google-client/remove").status_code, 409
            )
            self.client.post("/api/disconnect/gmail").raise_for_status()
            self.client.post("/api/google-client/remove").raise_for_status()
            self.assertFalse(self.snapshot()["canGmail"])

    def test_web_google_cancel_or_remove_cancels_pending_grants(self):
        with (
            patch.dict(
                c.os.environ, {"GOOGLE_CLIENT_ID": "", "GOOGLE_CLIENT_SECRET": ""}
            ),
            patch.object(c, "exchange") as exchange,
        ):
            self.client.post(
                "/api/google-client",
                json=dict(
                    client_id="test.apps.googleusercontent.com",
                    client_secret="synthetic",
                ),
            ).raise_for_status()
            for remove in [False, True]:
                url = self.client.post("/api/connect/gmail").json()["url"]
                q = parse_qs(urlparse(url).query)
                self.assertEqual(q["redirect_uri"], [c.ORIGIN + "/callback/gmail"])
                state = q["state"][0]
                if remove:
                    self.client.post("/api/google-client/remove").raise_for_status()
                else:
                    self.client.get(
                        "/callback/gmail",
                        params={"state": state, "error": "access_denied"},
                        follow_redirects=False,
                    )
                self.client.get(
                    "/callback/gmail",
                    params={"state": state, "code": "fake"},
                    follow_redirects=False,
                )
            exchange.assert_not_called()
            self.assertIsNone(self.snapshot()["gmail"])

    def test_reject_partial_gmail_permission(self):
        with patch.object(c.httpx, "Client") as mock:
            client = mock.return_value.__enter__.return_value
            client.post.return_value.raise_for_status.return_value.json.return_value = {
                "access_token": "mock",
                "refresh_token": "fake",
                "scope": "openid email",
            }
            with self.assertRaisesRegex(ValueError, "Send access missing"):
                c.exchange("gmail", code="test")
            client.get.assert_not_called()

    def test_mac_mail_explicit_self_only(self):
        with (
            patch.object(c, "apple_available", return_value=True),
            patch.object(c, "run_mail_script") as script,
        ):
            script.return_value = '["me@example.org","invalid,other@example.org","bad"]'
            self.assertTrue(self.snapshot()["canApple"])
            script.assert_not_called()
            self.assertEqual(self.client.post("/api/mail/test").status_code, 409)
            self.assertEqual(
                self.client.post("/api/mail/accounts").json(), ["me@example.org"]
            )
            self.assertEqual(
                self.client.post(
                    "/api/mail/apple", json={"address": "someone@example.org"}
                ).status_code,
                409,
            )
            self.assertIsNone(self.snapshot()["appleMail"])
            self.client.post(
                "/api/mail/apple", json={"address": "me@example.org"}
            ).raise_for_status()
            self.assertEqual(self.snapshot()["appleMail"], "me@example.org")
            self.assertIsNone(self.snapshot()["identity"])
            self.assertIsNone(self.snapshot()["gmail"])
            self.assertEqual(self.client.post("/api/connect/gmail").status_code, 409)
            with store.db() as s:
                store.reconcile(s, [task(1, server.now() + 500)], "test", server.now())
                self.assertEqual(len(s["pending"]), 1)
            script.return_value = "queued"
            self.client.post(
                "/api/mail/test", json={"address": "other@example.org"}
            ).raise_for_status()
            msg = script.call_args.args[0]
            self.assertEqual(msg["address"], "me@example.org")
            self.assertNotIn("Sensitive title", msg["body"])
            with store.db() as s:
                self.assertEqual(len(s["pending"]), 1)
            script.side_effect = RuntimeError("private-only")
            server.send_pending()
            self.assertNotIn("private-only", str(self.snapshot()))
            self.assertTrue(self.snapshot()["mailError"])
            script.side_effect = None
            server.send_pending()
            self.assertIn("Sensitive title", script.call_args.args[0]["body"])
            with store.db() as s:
                self.assertFalse(s["pending"])
            self.client.post("/api/disconnect/apple").raise_for_status()
            self.assertIsNone(self.snapshot()["appleMail"])
            self.assertTrue(self.snapshot()["tasks"])
            self.assertEqual(self.client.post("/api/mail/test").status_code, 409)

    def test_mail_unavailable_or_denied(self):
        with patch.object(c, "apple_available", return_value=False):
            self.assertFalse(self.snapshot()["canApple"])
            self.assertEqual(self.client.post("/api/mail/accounts").status_code, 404)
        with (
            patch.object(c, "apple_available", return_value=True),
            patch.object(c, "mail_accounts", side_effect=RuntimeError("private")),
        ):
            result = self.client.post("/api/mail/accounts")
            self.assertEqual(result.status_code, 409)
            self.assertNotIn("private", result.text)

    def test_mail_content_stays_out_of_command(self):
        with (
            patch.object(c, "apple_available", return_value=True),
            patch.object(c.subprocess, "run") as run,
        ):
            run.return_value.stdout = "queued\n"
            c.mail([], "America/Toronto", {"email": "me@example.org"})
            self.assertNotIn("me@example.org", str(run.call_args.args))
            self.assertIn("me@example.org", run.call_args.kwargs["input"])
            with self.assertRaises(ValueError):
                c.mail(
                    [],
                    "America/Toronto",
                    {"email": "me@example.org\nCc: bad@example.org"},
                )
            run.assert_called_once()

    def test_local_guard(self):
        for headers in [
            {"host": "example.org"},
            {"origin": "https://external.example"},
            {"X-Northweek": "0"},
        ]:
            self.assertEqual(
                self.client.get("/api/state", headers=headers).status_code, 403
            )

    def snapshot(self):
        return self.client.get("/api/state").json()

    def focus(self, action, status=200, **body):
        body.setdefault("version", self.snapshot()["focus"]["version"])
        res = self.client.post("/api/focus/" + action, json=body)
        self.assertEqual(res.status_code, status)
        return self.snapshot()["focus"]

    def test_blank_and_weekly(self):
        self.assertEqual(self.snapshot()["tasks"], {})
        self.client.post("/api/tasks", json=dict(title="First", week="2027-01-10"))
        self.assertEqual(
            next(iter(self.snapshot()["tasks"].values()))["week"], "2027-01-04"
        )

    def test_focus(self):
        self.client.post("/api/tasks", json=dict(title="Review"))
        key = next(iter(self.snapshot()["tasks"]))
        with patch.object(server, "milliseconds", return_value=10000):
            first = self.focus("start", task=key)
        self.assertEqual(first["active"]["task"], key)
        self.focus("start", 409)
        self.focus("pause", 409, version=0)
        with patch.object(store, "milliseconds", return_value=14000):
            paused = self.focus("pause")
        self.assertIsNone(paused["active"]["since"])
        self.assertEqual(paused["history"][0]["duration"], 4000)
        with patch.object(server, "milliseconds", return_value=22000):
            self.focus("resume")
        with patch.object(store, "milliseconds", return_value=24000):
            ended = self.focus("finish")
        self.assertIsNone(ended["active"])
        self.assertEqual([x["duration"] for x in ended["history"]], [2000, 4000])
        rid = ended["history"][0]["id"]
        changed = self.focus("edit", record=rid, duration=3000)
        self.assertEqual(changed["history"][0]["duration"], 3000)
        self.assertEqual(len(self.focus("delete", record=rid)["history"]), 1)
        self.focus("delete", 404, record=rid)
        self.assertEqual(self.focus("start")["active"]["task"], "")
        self.focus("finish")

    def test_close_timer_with_task(self):
        self.client.post("/api/tasks", json=dict(title="Read"))
        key = next(iter(self.snapshot()["tasks"]))
        for action in ("done", "delete"):
            self.focus("start", task=key)
            self.client.post(f"/api/tasks/{key}/{action}")
            self.assertIsNone(self.snapshot()["focus"]["active"])
            self.focus("start", 409, task=key)
            if action == "done":
                self.client.post(f"/api/tasks/{key}/open")

    def test_scheduled_task(self):
        block = dict(day="2027-01-10", start="16:15", end="17:30")

        def save(**changes):
            return self.client.post(
                "/api/tasks", json={"title": "Study", "block": {**block, **changes}}
            ).status_code

        self.assertEqual(save(end="15:00"), 422)
        self.assertEqual(save(day="2027-03-14", start="02:30"), 422)
        self.assertEqual(save(), 200)
        events = Calendar.from_ical(self.client.get("/api/export").content).walk(
            "VEVENT"
        )
        self.assertEqual(len(events), 1)
        self.assertEqual(
            (events[0].decoded("dtend") - events[0].decoded("dtstart")).seconds, 4500
        )

    def test_identity_flow(self):

        def login():
            url = self.client.post("/api/login/chatgpt").json()["url"]
            return {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}

        params = login()
        self.assertEqual(params["client_id"], "dynamic_agent_client")
        self.assertEqual(params["code_challenge_method"], "S256")
        self.assertNotIn("client_secret", params)

        def callback(state, **kwargs):
            return self.client.get(
                "/auth/callback",
                params=dict(state=state, code="synthetic", **kwargs),
                follow_redirects=False,
            ).headers["location"]

        with (
            patch.object(c.httpx, "Client") as client,
            patch.object(c.KEYS, "get_signing_key_from_jwt"),
            patch.object(c.jwt, "decode") as decode,
        ):
            client.return_value.__enter__.return_value.post.return_value.raise_for_status.return_value.json.return_value = {
                "id_token": "fake-private-id"
            }
            self.assertEqual(callback("wrong"), "/#failed")
            self.assertEqual(callback(params["state"]), "/#failed")
            decode.assert_not_called()
            params = login()
            decode.return_value = dict(sub="user1", nonce="bad-nonce")
            self.assertEqual(callback(params["state"], client_id="issued"), "/#failed")
            params = login()
            decode.return_value = dict(
                sub="user1", nonce=params["nonce"], email="test@example.org"
            )
            self.assertEqual(
                callback(params["state"], client_id="issued"), "/#connected"
            )
            self.assertEqual(decode.call_args.kwargs["audience"], "issued")
            self.assertEqual(callback(params["state"], client_id="issued"), "/#failed")
            self.assertEqual(self.snapshot()["identity"]["provider"], "ChatGPT")
            self.assertNotIn("fake-private-id", str(self.snapshot()))
            self.client.post("/api/signout")
            self.assertIsNone(self.snapshot()["identity"])
            next_params = login()
            self.assertEqual(next_params["client_id"], "issued")
            self.assertEqual(
                params["ext_agent_host_id"], next_params["ext_agent_host_id"]
            )
            self.assertEqual(
                callback(next_params["state"], client_id="other"), "/#failed"
            )

    def test_google_identity_separate_from_gmail(self):
        with patch.dict(
            c.os.environ, {"GOOGLE_CLIENT_ID": "", "GOOGLE_CLIENT_SECRET": ""}
        ):
            self.assertFalse(self.snapshot()["canGmail"])
            res = self.client.post(
                "/api/google-client",
                json=dict(
                    client_id="example.apps.googleusercontent.com",
                    client_secret="synthetic-private",
                ),
            )
            self.assertEqual(res.status_code, 200)
            self.assertNotIn("synthetic-private", str(self.snapshot()))
            url = self.client.post("/api/login/google").json()["url"]
            self.assertNotIn("gmail.send", url)
            state = server.attempts["google"][0]
            with patch.object(c.httpx, "Client") as mock:
                client = mock.return_value.__enter__.return_value
                client.post.return_value.raise_for_status.return_value.json.return_value = {
                    "access_token": "example-token"
                }
                client.get.return_value.raise_for_status.return_value.json.return_value = {
                    "email": "tester@example.org",
                    "email_verified": True,
                    "sub": "abc",
                }
                self.client.get(
                    "/callback/google",
                    params={"state": state, "code": "example"},
                    follow_redirects=False,
                )
            self.assertEqual(self.snapshot()["identity"]["provider"], "Google")
            self.assertIsNone(self.snapshot()["gmail"])

    def test_import_and_hide_course(self):
        meeting = dict(
            code="ABC101", room="Lecture hall", day=0, start="09:00", end="10:00"
        )
        term = dict(
            name="Example",
            start="2027-01-04",
            end="2027-02-01",
            meetings=[meeting, dict(meeting, day=2)],
        )
        self.client.post("/api/term", json=term).raise_for_status()
        self.assertEqual(
            self.snapshot()["courses"], [{"name": "ABC101", "imported": True}]
        )
        self.assertEqual(
            self.client.post("/api/courses/add", json={"name": " abc101 "}).status_code,
            409,
        )
        self.client.post(
            "/api/courses/remove", json={"name": "ABC101"}
        ).raise_for_status()
        self.assertFalse(self.snapshot()["courses"])
        self.assertEqual(len(self.snapshot()["term"]["meetings"]), 2)
        self.client.post("/api/courses/add", json={"name": "abc101"}).raise_for_status()
        self.assertEqual(self.snapshot()["courses"][0]["name"], "ABC101")

    def test_custom_project_survives_term_change(self):
        name = "Robot lab"
        self.client.post("/api/courses/add", json=dict(name=name)).raise_for_status()
        term = dict(name="Next term", start="2027-01-04", end="2027-04-01", meetings=[])
        self.client.post("/api/term", json=term).raise_for_status()
        self.assertEqual(
            self.snapshot()["courses"], [{"name": name, "imported": False}]
        )
        self.client.post(
            "/api/tasks",
            json=dict(
                title="Review wiring", course=name, estimatedHours=1.5, priority="High"
            ),
        ).raise_for_status()
        key = next(iter(self.snapshot()["tasks"]))
        self.focus("start", task=key)
        self.client.post(
            "/api/courses/rename", json=dict(previous=name, name="Robotics")
        ).raise_for_status()
        self.client.post(
            "/api/courses/remove", json=dict(name="Robotics")
        ).raise_for_status()
        state = self.snapshot()
        self.assertEqual(state["courses"], [])
        self.assertEqual(state["tasks"][key]["course"], "Robotics")
        self.assertEqual(state["tasks"][key]["estimatedHours"], 1.5)
        self.assertEqual(state["tasks"][key]["priority"], "High")
        self.assertEqual(state["focus"]["active"]["task"], key)

    def test_course_validation(self):
        for name in [" ", "x" * 61, "two\nlines"]:
            self.assertEqual(
                self.client.post("/api/courses/add", json=dict(name=name)).status_code,
                422,
            )
        self.assertEqual(
            self.client.post(
                "/api/courses/rename", json=dict(name="Example")
            ).status_code,
            409,
        )
        for name in ["Study", "Lab"]:
            self.client.post(
                "/api/courses/add", json=dict(name=name)
            ).raise_for_status()
        self.assertEqual(
            self.client.post(
                "/api/courses/rename", json=dict(previous="Lab", name="STUDY")
            ).status_code,
            409,
        )
        self.assertEqual(len(self.snapshot()["courses"]), 2)

    def test_assignment_changes(self):
        body = dict(title="Read", due="2027-02-05T20:45")
        self.client.post("/api/tasks", json=body).raise_for_status()
        key = next(iter(self.snapshot()["tasks"]))
        item = self.snapshot()["tasks"][key]
        self.assertEqual(item["priority"], "Normal")
        self.assertIsNone(item["estimatedHours"])
        path = f"/api/tasks/{key}"
        for fields in [
            dict(estimatedHours=0),
            dict(estimatedHours=-1),
            dict(priority="unknown"),
        ]:
            self.assertEqual(
                self.client.post(path, json={**body, **fields}).status_code, 422
            )
        self.client.post(
            path, json=dict(body, estimatedHours=2.75, priority="Low")
        ).raise_for_status()
        self.client.post(path, json=dict(body, title="Review")).raise_for_status()
        self.assertEqual(self.snapshot()["tasks"][key]["estimatedHours"], 2.75)
        self.assertEqual(self.snapshot()["tasks"][key]["priority"], "Low")
        self.client.post(
            path, json=dict(body, estimatedHours=None, priority="Normal")
        ).raise_for_status()
        self.assertIsNone(self.snapshot()["tasks"][key]["estimatedHours"])

    def weekly_plan(self, week="2027-02-03", limits=None, stamp=NOW, status=200):
        with patch.object(server, "now", return_value=stamp):
            res = self.client.post(
                "/api/week-plan", json={"week": week, "limits": limits}
            )
        self.assertEqual(res.status_code, status, res.text)
        return res.json()

    def test_week_saved_locally(self):
        for day in ("2027-02-03", "2027-02-10"):
            self.client.post(
                "/api/tasks", json=dict(title=day, week=day)
            ).raise_for_status()
        with patch.object(planner, "study", side_effect=AssertionError("offline only")):
            first = self.weekly_plan()
            self.assertEqual(len(first["slots"]), 1)
            self.assertEqual(first["slots"][0]["day"], "2027-02-01")
            self.assertEqual(self.weekly_plan()["slots"], first["slots"])
            second = self.weekly_plan("2027-02-08")
        self.assertNotEqual(first["slots"][0]["task"], second["slots"][0]["task"])
        self.weekly_plan(stamp=NOW + 86400 * 60, status=409)
        self.assertEqual(
            self.snapshot()["weekPlans"], {"2027-02-01": first, "2027-02-08": second}
        )
        self.assertTrue(
            all(t["block"] is None for t in self.snapshot()["tasks"].values())
        )

    def test_week_fits_classes_fixed_work_breaks_and_deadline(self):
        day = "2027-02-01"
        meeting = dict(code="Lab", day=0, start="08:00", end="09:00")
        self.client.post(
            "/api/term",
            json=dict(name="Test", start=day, end="2027-04-01", meetings=[meeting]),
        ).raise_for_status()
        block = dict(day=day, start="09:00", end="09:30")
        self.client.post(
            "/api/tasks", json=dict(title="Reserved", block=block)
        ).raise_for_status()
        self.client.post(
            "/api/tasks", json=dict(title="Write", estimatedHours=3, due=day + "T11:30")
        ).raise_for_status()
        response = self.weekly_plan(
            limits={"start": "08:00", "end": "19:00", "daily": [200] * 7}
        )
        self.assertEqual(
            [(x["day"], x["start"], x["end"]) for x in response["slots"]],
            [(day, "09:45", "10:45"), (day, "11:00", "11:30")],
        )
        self.assertEqual(response["missing"][0]["minutes"], 90)

    def test_week_priority_and_study_time(self):
        for name in ["Low", "High"]:
            self.client.post(
                "/api/tasks", json=dict(title=name, week="2027-02-01", priority=name)
            ).raise_for_status()
        with store.db() as s:
            key = next(k for k, t in s["tasks"].items() if t["priority"] == "High")
            s["focus"]["history"].append({"task": key, "duration": 900000})
        result = self.weekly_plan(
            limits={"start": "10:00", "end": "15:00", "daily": [0, 45, 0, 0, 0, 0, 0]}
        )
        self.assertEqual(
            result["slots"],
            [dict(day="2027-02-02", task=key, start="10:00", end="10:45")],
        )
        self.assertEqual(result["missing"][0]["minutes"], 60)
        self.assertEqual(self.snapshot()["weekLimits"], result["limits"])

    def test_elapsed_blocks_are_kept_and_overdue_work_not_scheduled(self):
        self.client.post(
            "/api/tasks", json={"title": "Draft", "due": "2027-02-01T09:30"}
        ).raise_for_status()
        old = self.weekly_plan()
        self.assertEqual(len(old["slots"]), 1)
        after = datetime.fromisoformat("2027-02-01T10:00-05:00").timestamp()
        self.client.post(
            "/api/tasks", json={"title": "Read", "week": "2027-02-01"}
        ).raise_for_status()
        self.assertEqual(self.weekly_plan(stamp=after)["slots"][0], old["slots"][0])
        self.weekly_plan(stamp=after, status=200)
        self.assertEqual(
            self.snapshot()["weekPlans"]["2027-02-01"]["missing"][0]["minutes"], 60
        )

    def test_week_validation_and_zone(self):
        for daily in [[120] * 6, [90] * 6 + [-1], [800] * 7]:
            self.weekly_plan(
                limits={"start": "08:00", "end": "22:00", "daily": daily}, status=422
            )
        self.weekly_plan(
            limits={"start": "19:00", "end": "09:00", "daily": [100] * 7}, status=422
        )
        self.assertFalse(self.snapshot()["weekPlans"])
        self.client.post(
            "/api/tasks", json=dict(title="Sunday", due="2027-02-08T02:00Z")
        ).raise_for_status()
        self.assertEqual(len(self.weekly_plan()["slots"]), 1)
        self.assertFalse(self.weekly_plan("2027-02-08")["slots"])

    def test_semester_history_and_manual_week_numbers(self):
        a = dict(name="Fall", start="2026-09-08", end="2026-12-24")
        b = dict(name="Winter", start="2027-01-07", end="2027-04-30")
        self.client.post("/api/term-dates", json=a).raise_for_status()
        self.assertEqual(self.client.post("/api/term-dates", json=a).status_code, 409)
        for t in (a, b):
            self.client.post("/api/term", json=dict(t, meetings=[])).raise_for_status()
        self.assertEqual(self.snapshot()["termDates"], [a])
        self.assertEqual(self.snapshot()["term"]["start"], b["start"])
        self.assertEqual(
            self.client.post(
                "/api/term-dates", json=dict(b, previous=a["start"])
            ).status_code,
            409,
        )
        self.assertEqual(self.snapshot()["termDates"], [a])

    def test_clear_only_upcoming_slots_in_selected_week(self):
        day = "2027-02-01"
        self.client.post(
            "/api/tasks", json=dict(title="Read", week=day, estimatedHours=2)
        ).raise_for_status()
        first = self.weekly_plan()
        second = self.weekly_plan("2027-02-08")
        after = datetime.fromisoformat("2027-02-01T10:00-05:00").timestamp()
        with patch.object(server, "now", return_value=after):
            self.client.post(
                "/api/week-plan", json=dict(week=day, clear=True)
            ).raise_for_status()
        state = self.snapshot()
        self.assertEqual(state["weekPlans"][day]["slots"], first["slots"][:1])
        self.assertEqual(state["weekPlans"]["2027-02-08"], second)
        self.assertEqual(len(state["tasks"]), 1)

    def test_no_study_in_the_spring_clock_gap(self):
        self.client.post(
            "/api/tasks", json=dict(title="Read", week="2027-03-14")
        ).raise_for_status()
        result = self.weekly_plan(
            "2027-03-14", limits=dict(start="02:00", end="04:00", daily=[0] * 6 + [120])
        )
        self.assertEqual(result["slots"][0]["start"], "03:00")


class QuercusDeveloper(unittest.TestCase):
    """Synthetic credentials and HTTP fixtures only. Never contact a live school."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(patch.object(store, "HOME", Path(temp.name)))
        self.enterContext(patch.object(c, "CANVAS", c.QUERCUS))
        self.enterContext(patch.object(c, "DEV", True))
        self.enterContext(patch.object(c, "FEED", ""))
        self.enterContext(patch.object(c, "_session", {}))
        self.enterContext(patch.object(c, "mac_vault", return_value=None))
        self.enterContext(patch.object(server, "now", return_value=NOW))
        self.enterContext(patch.object(c.time, "time", return_value=NOW))
        self.client = TestClient(
            server.app,
            base_url=c.ORIGIN,
            headers={"X-Northweek": "1", "Origin": c.ORIGIN},
        )
        self.fake = "local-fixture-only"
        self.calls = []
        self.user = 14
        self.status = 200
        self.rows = [
            dict(id=7, name="Undated"),
            dict(id=8, name="Soon", due_at=self.utc(NOW + 3600)),
            dict(id=9, name="Marked", submission={"workflow_state": "graded"}),
            dict(id=10, name="Hidden", published=False),
        ]
        real_client = httpx.Client
        self.enterContext(
            patch.object(
                c.httpx,
                "Client",
                side_effect=lambda **kw: real_client(
                    transport=httpx.MockTransport(self.reply), **kw
                ),
            )
        )

    def utc(self, when):
        return datetime.fromtimestamp(when, timezone.utc).isoformat()

    def reply(self, r):
        self.calls.append(r.url.path)
        self.assertEqual(r.method, "GET")
        self.assertEqual(r.url.host, "q.utoronto.ca")
        self.assertTrue(r.headers["Authorization"].startswith("Bearer "))
        self.assertNotIn(self.fake, str(r.url))
        if r.url.path == "/api/v1/users/self/profile":
            return httpx.Response(
                200, json=dict(id=self.user, primary_email="ignored@example.org")
            )
        if r.url.path == "/api/v1/courses":
            return httpx.Response(
                200,
                json=[
                    {"id": 1, "course_code": "ABC100"},
                    {"id": 2, "course_code": "NO TASKS"},
                ],
            )
        self.assertEqual(r.url.params["include[]"], "submission")
        if r.url.path == "/api/v1/courses/2/assignments":
            return httpx.Response(self.status, json=[])
        return httpx.Response(200, json=self.rows)

    def connect(self, status=200, **fields):
        data = dict(token=self.fake, expires="2027-01-20T10:00")
        res = self.client.post("/api/dev/quercus", json={**data, **fields})
        self.assertEqual(res.status_code, status, res.text)
        self.assertNotIn(self.fake, res.text)
        return res.json()

    def state(self):
        res = self.client.get("/api/state")
        self.assertNotIn(self.fake, res.text)
        self.assertNotIn("ignored@example.org", res.text)
        return res.json()

    def test_disabled_by_default_and_bound_to_one_origin(self):
        with patch.object(c, "DEV", False):
            self.assertIsNone(self.state()["developer"])
            self.connect(404)
        with patch.object(c, "CANVAS", "https://example.org"):
            self.connect(404)
        res = self.client.post(
            "/api/dev/quercus", json={}, headers={"Origin": "https://example.org"}
        )
        self.assertEqual(res.status_code, 403)
        self.assertFalse(self.calls)

    def test_deadlines_and_bad_input_are_private(self):
        for date in ("2027-01-01T00:00", "2027-05-08T12:00", "not-a-date"):
            self.connect(422, expires=date)
        self.connect(422, unexpected=self.fake)
        self.connect(422, token=self.fake + " bad")
        self.assertFalse(self.calls)
        self.assertFalse(self.state()["canvas"])

    def test_courses_and_submission_sync(self):
        self.assertEqual(self.connect(), dict(courses=2, assignments=3))
        state = self.state()
        self.assertEqual(state["developer"]["status"], "Connected")
        self.assertEqual(
            [row["name"] for row in state["courses"]], ["ABC100", "NO TASKS"]
        )
        self.assertEqual(state["tasks"]["canvas-1-7"]["week"], "2027-01-11")
        self.assertTrue(state["tasks"]["canvas-1-9"]["done"])
        self.assertEqual(state["tasks"]["canvas-1-9"]["submissionStatus"], "Graded")
        self.assertEqual([a["kind"] for a in state["alerts"]], ["Due within 72 hours"])
        self.rows[1]["submission"] = {"submitted_at": "2027-01-15T08:00:00Z"}
        self.rows.append(dict(id=11, name="New assignment"))
        server.sync()
        server.sync()
        state = self.state()
        self.assertTrue(state["tasks"]["canvas-1-8"]["submitted"])
        self.assertEqual([a["kind"] for a in state["alerts"]].count("New item"), 1)
        self.assertEqual(state["tasks"]["canvas-1-11"]["week"], "2027-01-11")
        self.assertNotIn(
            self.fake.encode(), (store.HOME / "planner.sqlite3").read_bytes()
        )
        self.client.post(
            "/api/courses/remove", json=dict(name="ABC100")
        ).raise_for_status()
        server.sync()
        self.assertEqual(len(self.state()["courses"]), 1)
        self.client.post(
            "/api/courses/add", json=dict(name="ABC100")
        ).raise_for_status()
        self.assertTrue(self.state()["courses"][0]["imported"])

    def test_rotation_is_atomic_and_reuses_the_same_baseline(self):
        self.connect()
        previous = self.state()
        self.status = 403
        self.connect(400, token="other-synthetic")
        self.assertEqual(self.state()["tasks"], previous["tasks"])
        self.assertEqual(list(c._session.values()), [self.fake])
        self.status = 200
        self.user = 88
        self.connect(409)
        self.user = 14
        self.rows.append(dict(id=33, name="New"))
        self.connect(token="other-synthetic")
        self.assertEqual(list(c._session.values()), ["other-synthetic"])
        self.assertEqual(len(self.state()["alerts"]), 2)
        self.client.post("/api/disconnect/canvas").raise_for_status()
        self.assertFalse(c._session)
        self.assertFalse(self.state()["courses"])
        self.assertFalse(self.state()["tasks"])

    def test_rejection_and_expired_session_do_not_erase_work(self):
        self.connect()
        self.status = 401
        server.sync()
        self.assertEqual(self.state()["developer"]["status"], "Rejected")
        self.calls.clear()
        server.sync()
        self.assertFalse(self.calls)
        self.assertEqual(len(self.state()["tasks"]), 3)
        self.status = 200
        self.connect()
        c._session.clear()
        self.assertEqual(self.state()["developer"]["status"], "Session ended")
        server.sync()
        self.assertTrue(self.state()["tasks"])

    def test_expiry_warning_windows_and_mail(self):
        self.connect()
        with store.db() as s:
            s["auth"]["gmail"] = {}
            expiry = s["auth"]["canvas"]["expires"]
            for lead in [72 * 3600, 24 * 3600, 0]:
                for _ in range(2):
                    store.reminders(s, expiry - lead)
                self.assertEqual(len(s["pending"]), 1)
                self.assertEqual(s["pending"][0]["task"], "quercus-access")
            notices = [x for x in s["alerts"] if x["task"] == "quercus-access"]
            self.assertEqual(len(notices), 3)
            self.assertNotIn(self.fake, store.digest(notices, s["zone"]))
        self.calls.clear()
        with (
            patch.object(c.time, "time", return_value=expiry),
            patch.object(server, "now", return_value=expiry),
        ):
            server.sync()
            self.assertEqual(self.state()["developer"]["status"], "Expired")
        self.assertFalse(self.calls)
        self.assertFalse(c._session)

    def test_keychain_opt_in_and_failure(self):
        self.connect(409, remember=True)
        self.assertFalse(self.state()["canvas"])
        vault = MagicMock()
        vault.get_password.return_value = self.fake
        with patch.object(c, "mac_vault", return_value=vault):
            self.connect(remember=True)
            vault.set_password.assert_called_once()
            c._session.clear()
            server.sync()
            self.assertTrue(self.state()["tasks"])
            vault.get_password.assert_called_once()
            self.client.post("/api/disconnect/canvas").raise_for_status()
            vault.delete_password.assert_called_once()

    def test_status_labels(self):
        for sub, label in [
            ({}, "Unknown"),
            ({"excused": True}, "Excused"),
            ({"missing": True}, "Missing"),
            ({"missing": True, "workflow_state": "graded"}, "Missing"),
            ({"workflow_state": "unsubmitted"}, "Not submitted"),
            ({"workflow_state": "pending_review"}, "Submitted"),
        ]:
            self.assertEqual(c.submission_status(sub), label)

    def test_remote_effort_is_local_across_sync(self):
        self.connect()
        path = "/api/effort/canvas-1-7"
        self.client.post(
            path, json=dict(estimatedHours=2.25, priority="High")
        ).raise_for_status()
        self.assertEqual(
            self.client.post(path, json=dict(due="2027-02-08")).status_code, 422
        )
        self.rows[0]["name"] = "New title"
        server.sync()
        work = self.state()["tasks"]["canvas-1-7"]
        self.assertEqual(
            (work["title"], work["estimatedHours"], work["priority"]),
            ("New title", 2.25, "High"),
        )
        self.assertEqual(work["week"], "2027-01-11")
