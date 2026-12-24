"""Run offline. Fake all service boundaries, use a throwaway database."""

import base64
import io
import tempfile
import unittest
from datetime import datetime, timezone
from email import message_from_bytes
from pathlib import Path
from unittest.mock import MagicMock, patch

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

    def test_local_guard(self):
        for headers in [
            {"host": "example.org"},
            {"origin": "https://external.example"},
            {"X-Northweek": "0"},
        ]:
            self.assertEqual(
                self.client.get("/api/state", headers=headers).status_code, 403
            )
