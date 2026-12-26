"""Offline release and course tests. Never use a real account or system installer."""

import hashlib
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

import httpx
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

from nortivation import app, planner, releases, store, updates
from nortivation import connections as conn


class Occurrences(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "HOME", self.root))
        self.enterContext(patch.object(conn, "CANVAS", conn.QUERCUS))
        self.zone = ZoneInfo("America/Toronto")
        self.day = date(2027, 1, 11)
        self.now = int(datetime(2027, 1, 11, 8, tzinfo=self.zone).timestamp())
        self.enterContext(patch.object(updates.time, "time", return_value=self.now))
        self.client = TestClient(
            app.app,
            base_url=conn.ORIGIN,
            headers={"X-Nortivation": "1", "Origin": conn.ORIGIN},
        )
        self.course = dict(id=15, code="ABC100H1 S", termName="Winter 2027")
        self.meeting = dict(
            code="ABC100",
            section="LEC0101",
            room="B",
            start="10:00",
            end="11:00",
            day=0,
            repeat=1,
        )
        self.term = dict(
            name="Winter",
            start="2027-01-04",
            end="2027-04-30",
            meetings=[self.meeting, dict(self.meeting, repeat=2, section="TUT0101")],
            skip=[],
        )
        self.ref = dict(day=self.day.isoformat(), index=0)
        with store.db() as s:
            s.update(
                term=self.term,
                auth={
                    "canvas": dict(user="mock", courseUpdates=True),
                    "gmail": {"email": "student@example.org"},
                },
                canvasCourses=[
                    self.course,
                    dict(self.course, id=8, termName="Fall 2026"),
                ],
            )

    def post(self, path, data):
        return self.client.post("/api/" + path, json=data)

    def detail(self):
        return self.post("brief", self.ref).raise_for_status().json()

    def source(self, text):
        doc = dict(
            title="Class notice",
            course=self.course["code"],
            body=text,
            source="Announcement",
            stamp="2027-01-10T10:00:00Z",
            url=conn.CANVAS + "/courses/15/discussion_topics/4",
        )
        return dict(
            items=list(updates.interpret(doc, self.term, self.zone)),
            checked=self.now,
            error="",
            clipped=False,
            source="Announcement",
            course=doc["course"],
            offering=self.course,
        )

    def test_match_one_class_and_only_this_offering_deadlines(self):
        with store.db() as s:
            s["courseNotices"] = {
                "15:Announcement": self.source(
                    "<p>LEC0101 moved to Room 203 on Jan 11.</p><p>Bring a laptop to LEC0101 on Jan 11.</p>"
                )
            }
            for cid, d in [(15, 1), (8, 2), (15, 20)]:
                ident = f"canvas-{cid}-{d}"
                s["tasks"][ident] = dict(
                    id=ident,
                    source="Canvas",
                    title="Homework",
                    done=False,
                    course="ABC100",
                    due=self.now + 86400 * d,
                )
        detail = self.detail()
        self.assertEqual(detail["status"], "Verify change or quiz")
        self.assertIn("bring", detail["sources"][1]["fields"])
        self.assertEqual(detail["meeting"]["room"], "B")
        self.assertEqual([t["id"] for t in detail["deadlines"]], ["canvas-15-1"])
        self.assertEqual(self.post("brief", dict(self.ref, index=1)).status_code, 409)
        self.assertEqual(
            self.post("brief", dict(self.ref, day="2027-01-18")).json()["sources"], []
        )
        with store.db() as s:
            s["error"] = "offline"
        self.assertFalse(self.detail()["sources"])
        with store.db() as s:
            s["term"]["skip"] = [self.ref["day"]]
        self.assertEqual(self.post("brief", self.ref).status_code, 409)

    def test_quiz_and_time_language(self):
        for text, kind in [
            ("LEC0101 will start at 11 on Jan 11.", "Class change"),
            ("New location for LEC0101 on Jan 11.", "Class change"),
            ("LEC0101 quiz on Jan 11.", "Quiz"),
            ("LEC0101 is not being moved on Jan 11.", "Check class"),
        ]:
            with self.subTest(text=text):
                item = self.source(text)["items"][0]
                self.assertEqual(item["kind"], kind)
                self.assertEqual(bool(item["links"]), kind != "Check class")
        self.assertFalse(
            any(n["kind"] == "Quiz" for n in self.source("No quiz on Jan 11.")["items"])
        )

    def test_first_read_edits_and_email_disablement(self):
        a = self.source("LEC0101 quiz on Jan 11.")
        b = self.source("LEC0101 moved to BA 100 on Jan 11.")
        with store.db() as s:
            updates.new_notices(s, {}, a, self.day)
            self.assertFalse(s["alerts"])
            updates.new_notices(s, a, b, self.day)
            self.assertEqual(len(s["alerts"]), 1)
            self.assertFalse(s["pending"])
        self.post("course-updates", {"action": "mail-on"}).raise_for_status()
        with store.db() as s:
            s["courseNotices"] = {"15:Announcement": a}
            for _ in range(2):
                updates.new_notices(s, b, a, self.day)
            store.reminders(s, self.now)
            self.assertEqual(len(s["pending"]), 1)
            body = store.digest(s["pending"], s["zone"])
            self.assertIn("Quiz", body)
            self.assertIn("2027-01-11", body)
            self.assertNotIn("No due date", body)
            s["courseNotices"] = {"15:Announcement": b}
            store.reminders(s, self.now)
            self.assertFalse(s["pending"])
        self.post("course-updates", {"action": "mail-off"}).raise_for_status()
        self.assertFalse(self.client.get("/api/state").json()["courseUpdates"]["mail"])

    def test_local_notes_locked_to_one_occurrence(self):
        target = dict(self.ref, key=self.detail()["key"])
        self.post(
            "brief/save", dict(target, notes={"topic": "Circuits"})
        ).raise_for_status()
        self.assertEqual(self.detail()["saved"]["notes"], {"topic": "Circuits"})
        self.assertFalse(
            self.post("brief", dict(self.ref, day="2027-01-18")).json()["saved"]
        )
        self.post("brief/save", dict(target, notes={})).raise_for_status()
        self.assertFalse(self.detail()["saved"])
        with store.db() as s:
            s["term"]["meetings"][0]["code"] = "ABC101"
        self.assertEqual(
            self.post("brief/save", dict(target, notes={"topic": "wrong"})).status_code,
            409,
        )

    def test_syllabus_and_pdf_are_local_until_opt_in(self):
        target = dict(self.ref, key=self.detail()["key"])
        with (
            patch.object(planner, "ask") as ask,
            patch.object(conn, "token", return_value={"access": "mock"}),
            patch.object(
                conn,
                "pages",
                return_value=[
                    dict(id=8, syllabus_body="Not for this term"),
                    dict(
                        id=15,
                        syllabus_body="<p>Week 1: Old</p><p>Week 2: Lab</p><p>Week 3: Other</p>",
                    ),
                ],
            ),
        ):
            result = self.post("brief/syllabus", target).raise_for_status().json()
            self.assertEqual(result["selection"], "Week 2: Lab")
            self.assertNotIn("Not for this term", result["text"])
            buffer = io.BytesIO()
            doc = canvas.Canvas(buffer)
            doc.drawString(40, 600, "Lab 2 review. student@example.org")
            doc.save()
            result = (
                self.client.post("/api/brief/pdf", content=buffer.getvalue())
                .raise_for_status()
                .json()
            )
            self.assertIn("Lab 2", result["text"])
            self.assertNotIn("@", result["text"])
            self.assertEqual(
                self.client.post("/api/brief/pdf", content=b"no").status_code, 422
            )
            self.assertFalse(ask.called)

    def test_user_approved_text_and_verified_quotes_only(self):
        target = dict(
            self.ref,
            key=self.detail()["key"],
            text="Bring a pen. Private student@example.org 123456789 https://example.org Bearer fake123",
        )
        with patch.object(
            planner,
            "ask",
            return_value=json.dumps(
                {
                    "items": [
                        dict(field="bring", detail="Take a pen", quote="Bring a pen"),
                        dict(field="changes", detail="Cancelled", quote="Not in text"),
                    ]
                }
            ),
        ) as ask:
            prompt = (
                self.post("brief/preview", target).raise_for_status().json()["prompt"]
            )
            self.assertEqual(
                self.post("brief/analyze", dict(target, consent=False)).status_code, 403
            )
            self.assertEqual(
                self.post("brief/analyze", dict(target, consent="true")).status_code,
                422,
            )
            self.assertFalse(ask.called)
            result = (
                self.post("brief/analyze", dict(target, consent=True))
                .raise_for_status()
                .json()
            )
            ask.assert_called_once_with(prompt)
            for hidden in (
                "student@example.org",
                "123456789",
                "example.org",
                "ABC100",
                "fake123",
            ):
                self.assertNotIn(hidden, prompt)
            self.assertEqual(len(result["items"]), 1)
            self.assertFalse(self.detail()["saved"])
            self.assertFalse(planner.busy.locked())

    def test_update_requires_origin_confirmation_and_an_idle_timer(self):
        data = dict(action="install", tag="v0.12.0")
        with patch.object(releases, "start", return_value=True) as start:
            self.assertEqual(self.post("software", data).status_code, 403)
            data["confirm"] = True
            self.assertEqual(
                self.client.post(
                    "/api/software",
                    json=data,
                    headers={"Origin": "https://example.org"},
                ).status_code,
                403,
            )
            with store.db() as s:
                s["focus"]["active"] = dict(task=None, since=1)
            self.assertEqual(self.post("software", data).status_code, 409)
            self.assertFalse(start.called)
            with store.db() as s:
                s["focus"]["active"] = None
            self.post("software", data).raise_for_status()
            start.assert_called_once_with("install", "v0.12.0")


class Releases(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.name = "Nortivation-Windows-x64-Setup.exe"
        self.tag = "v0.12.1"

    def test_assets_and_order(self):
        self.assertEqual(
            releases.asset_name("darwin", "arm64"),
            "Nortivation-macOS-Apple-Silicon.dmg",
        )
        self.assertEqual(
            releases.asset_name("darwin", "x86_64"), "Nortivation-macOS-Intel.dmg"
        )
        self.assertEqual(releases.asset_name("win32", "AMD64"), self.name)
        with self.assertRaises(ValueError):
            releases.asset_name("linux", "arm64")
        with patch.object(releases, "asset_name", return_value=self.name):
            self.assertEqual(
                releases.read_release({"tag_name": "v0.9.1"})[0]["status"], "current"
            )
            data = dict(
                tag_name=self.tag,
                assets=[
                    dict(
                        name=name,
                        browser_download_url=f"{releases.SITE}/releases/download/{self.tag}/{name}",
                        digest="sha256:" + "a" * 64,
                        state="uploaded",
                        size=39,
                    )
                    for name in (self.name, "SHA256SUMS.txt")
                ],
            )
            self.assertEqual(releases.read_release(data)[0]["status"], "available")
            with self.assertRaises(ValueError):
                releases.read_release(dict(data, prerelease=True))
            data["assets"][0]["browser_download_url"] = "https://example.org/a.exe"
            with self.assertRaises(ValueError):
                releases.read_release(data)

    def test_download_checks_length_digest_and_redirects(self):
        entry = dict(
            url=releases.SITE + "/test", size=3, sha=hashlib.sha256(b"abc").hexdigest()
        )
        for i, response in enumerate(
            [
                httpx.Response(200, content=b"abc"),
                httpx.Response(200, content=b"bad"),
                httpx.Response(200, content=b"extra"),
                httpx.Response(302, headers={"location": "https://example.org/data"}),
            ]
        ):
            with httpx.Client(
                transport=httpx.MockTransport(lambda req, r=response: r)
            ) as client:
                if i:
                    with self.assertRaises(ValueError):
                        releases.fetch(client, entry, self.root / str(i))
                else:
                    releases.fetch(client, entry, self.root / str(i))
                    self.assertEqual((self.root / str(i)).read_bytes(), b"abc")

    def test_reject_new_tag_after_confirmation(self):
        with (
            patch.dict(
                releases.state,
                desktop=True,
                status="available",
                latest="v0.13.0",
                writable=True,
            ),
            patch.object(releases.threading, "Thread") as worker,
        ):
            self.assertFalse(releases.start("install", self.tag))
            worker.assert_not_called()

    def test_database_backup_and_failed_install_rollback(self):
        with closing(sqlite3.connect(self.root / "planner.sqlite3")) as db:
            db.execute("CREATE TABLE example AS SELECT 1 AS v")
            db.commit()
        releases.backup(self.root)
        (saved,) = (self.root / "backups").glob("*.sqlite3")
        with closing(sqlite3.connect(saved)) as db:
            self.assertEqual(db.execute("SELECT v FROM example").fetchone(), (1,))
        old = self.root / "original"
        old.mkdir()
        (old / "old").touch()
        job = self.root / "work"
        job.mkdir()
        with (
            patch.object(releases, "install", side_effect=lambda _, path: path.mkdir()),
            patch.object(releases, "smoke", side_effect=RuntimeError("unhealthy")),
            self.assertRaises(RuntimeError),
        ):
            releases.swap(job, old, self.tag)
        self.assertTrue((old / "old").is_file())
        self.assertFalse((job / "previous").exists())
