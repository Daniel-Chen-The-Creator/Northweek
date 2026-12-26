"""Install the produced artifact and exercise the bundled server with a temporary profile."""

import http.client
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / "release"


def run(*args):
    subprocess.run([str(arg) for arg in args], check=True, timeout=150)


@contextmanager
def installed(root):
    if sys.platform == "darwin":
        (image,) = RELEASE.glob("*.dmg")
        mount = root / "Volume"
        mount.mkdir()
        dest = root / "Applications" / "Nortivation.app"
        dest.parent.mkdir()
        run("hdiutil", "attach", "-readonly", "-nobrowse", "-mountpoint", mount, image)
        try:
            assert (mount / "Applications").is_symlink()
            run("ditto", mount / "Nortivation.app", dest)
        finally:
            run("hdiutil", "detach", mount)
        run("codesign", "--verify", "--deep", "--strict", dest)
        yield dest / "Contents/MacOS/Nortivation"
    elif sys.platform == "win32":
        (installer,) = RELEASE.glob("*.exe")
        dest = root / "App Folder"
        flags = ["/VERYSILENT", "/NORESTART", "/SUPPRESSMSGBOXES"]
        run(installer, *flags, "/SP-", f"/DIR={dest}", f"/LOG={root / 'setup.log'}")
        try:
            yield dest / "Nortivation.exe"
        finally:
            run(dest / "unins000.exe", *flags)
            assert not (dest / "Nortivation.exe").exists()
    else:
        yield ROOT / "dist/Nortivation/Nortivation"


def request(path, data=None, *, json_response=True):
    connection = http.client.HTTPConnection("127.0.0.1", 8765, timeout=15)
    headers = {"X-Nortivation": "1", "Origin": "http://127.0.0.1:8765"}
    if isinstance(data, dict):
        headers["Content-Type"] = "application/json"
        data = json.dumps(data).encode()
    try:
        connection.request("GET" if data is None else "POST", path, data, headers)
        result = connection.getresponse()
        payload = result.read()
        assert result.status == 200, (path, result.status, payload[:250])
        return json.loads(payload) if json_response else payload
    finally:
        connection.close()


def preview():
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer)
    for i, day in enumerate(
        "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()
    ):
        pdf.drawCentredString(60 + i * 80, 800, day)
    for i, text in enumerate(("ABC101H1 S", "LEC 0102", "10:00 - 11:00", "AA 120")):
        pdf.drawString(30, 760 - 15 * i, text)
    pdf.save()
    data = request("/api/preview/pdf", buffer.getvalue())
    assert data["meetings"][0]["start"] == "10:00"
    data.pop("warnings")
    data.update(name="Sample", start="2028-01-03", end="2028-02-14")
    request("/api/term", data)
    details = request("/api/brief", {"day": "2028-01-03", "index": 0})
    assert details["meeting"]["start"] == "10:00"
    assert "ABC101" in request("/api/brief/pdf", buffer.getvalue())["text"]
    assert b"VEVENT" in request("/api/export", json_response=False)


@contextmanager
def running(path, home):
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.upper().startswith(
            (
                "NORTIVATION_",
                "NORTHWEEK_",
                "PYTHON",
                "CANVAS_",
                "GOOGLE_",
                "CALENDAR_FEED",
            )
        )
    }
    # No pip, system Python or development virtual environment on the app's PATH.
    env.update(NORTIVATION_HOME=str(home), PATH=str(home))
    for name in ("stop", "ready", "error"):
        (home / name).unlink(missing_ok=True)
    command = [str(path), "--smoke-test"]
    proc = subprocess.Popen(command, env=env, cwd=home)
    try:
        deadline = time.monotonic() + 75
        while not (home / "ready").exists():
            if proc.poll() is not None or time.monotonic() > deadline:
                message = home / "error"
                if message.exists():
                    raise RuntimeError(message.read_text(encoding="utf-8"))
                raise RuntimeError(f"Installed app did not start ({proc.poll()})")
            time.sleep(0.1)
        yield command, env
    finally:
        (home / "stop").touch()
        try:
            code = proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            raise
    assert code == 0


def check(path, home):
    home.mkdir()
    (home / "isolated-test").touch()
    with running(path, home) as (command, env):
        first = request("/api/state")
        assert (
            first["tasks"] == {}
            and not first["gmail"]
            and not first["canvas"]
            and not first["term"]
            and not first["ai"]["active"]
            and not first["coach"]["monitoring"]
        )
        assert request("/api/coach")["picks"] == []
        mark = dict(
            course="ABC101", current=80, assessed=50, expected=90, target=85, credits=1
        )
        forecast = request("/api/coach/grades", {"courses": [mark]})
        assert forecast["courses"][0]["need"] == 90
        assert forecast["projected"] == 4
        for route in (
            "/",
            "/styles.css",
            "/app.js",
            "/icons.js",
            "/brief.js",
            "/brief.css",
            "/coach.js",
            "/coach.css",
            "/mark.svg",
            "/inter.woff2",
            "/ridge.svg",
            "/template.csv",
        ):
            assert request(route, json_response=False), route
        request("/api/zone", {"zone": "America/Vancouver"})
        request("/api/zone", {"zone": "America/Toronto"})
        preview()
        request("/api/tasks", {"title": "Review lab notes", "week": "2028-01-03"})
        (key,) = request("/api/state")["tasks"]
        request("/api/focus/start", {"task": key, "version": 0, "week": "2028-01-03"})
        time.sleep(1.1)
        request("/api/focus/finish", {"version": 1})
        request(
            "/api/week-choice", {"task": key, "selected": False, "week": "2028-01-03"}
        )
        subprocess.run(command, env=env, cwd=home, check=True, timeout=25)
        assert key in request("/api/state")["tasks"]
    with running(path, home):
        saved = request("/api/state")
        assert saved["tasks"][key]["title"] == "Review lab notes"
        assert saved["taskWeeks"][key] == []
        assert saved["focus"]["history"][0]["duration"] >= 1000
        assert saved["term"]["meetings"][0]["start"] == "10:00"
    print(
        "Verified embedded runtime, assets, time zones, PDF, calendar, focus, duplicate launch and restart."
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        home = root / "Test Profile"
        with installed(root) as exe:
            check(exe, home)
            sys.path.insert(0, str(ROOT))
            from desktop.launcher import VERSION
            from nortivation import releases

            assert VERSION == releases.VERSION
            releases.backup(home)
            assert list((home / "backups").glob("*.sqlite3"))
            if sys.platform in ("darwin", "win32"):
                job = root / "Update"
                job.mkdir()
                shutil.copy2(RELEASE / releases.asset_name(), job)
                bundle = exe.parents[2 if releases.MAC else 0]
                releases.swap(job, bundle, "v" + VERSION)
                assert releases.binary(job / "previous").is_file()
                check(exe, root / "After upgrade")
        assert (home / "planner.sqlite3").is_file()
