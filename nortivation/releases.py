"""Opt-in installation of a newer stable release. Never accept an installer URL from the UI."""

import hashlib
import os
import platform
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import closing
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx

VERSION = "0.11.0"
REPO = "Daniel-Chen-The-Creator/Nortivation"
SITE = "https://github.com/" + REPO
API = "https://api.github.com/repos/" + REPO + "/releases/latest"
MAC = sys.platform == "darwin"
NAME = "Nortivation.app" if MAC else "Nortivation"
LIMIT = 240_000_000
HOSTS = {
    "github.com",
    "release-assets.githubusercontent.com",
    "objects.githubusercontent.com",
}
lock = threading.Lock()
state = dict(
    current=VERSION,
    desktop=False,
    status="idle",
    latest="",
    notes="",
    error="",
    checked=0,
)
pending = None
shutdown = threading.Event()


def asset_name(system=None, cpu=None):
    system = system or sys.platform
    cpu = (cpu or platform.machine()).lower()
    if system == "darwin":
        if cpu in ("arm64", "aarch64"):
            return "Nortivation-macOS-Apple-Silicon.dmg"
        if cpu in ("x86_64", "amd64"):
            return "Nortivation-macOS-Intel.dmg"
    if (
        system == "win32"
        and cpu in ("x86_64", "amd64", "arm64")
        and sys.maxsize > 2**32
    ):
        return "Nortivation-Windows-x64-Setup.exe"
    raise ValueError("Unsupported platform")


def version(tag):
    if not re.fullmatch(r"v\d{1,5}\.\d{1,5}\.\d{1,5}", tag):
        raise ValueError("Invalid release tag")
    return tuple(int(x) for x in tag[1:].split("."))


def read_release(data):
    tag = data["tag_name"]
    if data.get("draft") or data.get("prerelease"):
        raise ValueError("Not stable")
    newer = version(tag) > version("v" + VERSION)
    result = dict(
        latest=tag,
        notes=(data.get("body") or "")[:2200],
        status="available" if newer else "current",
    )
    if not newer:
        return result, {}
    pairs = {}
    for name in (asset_name(), "SHA256SUMS.txt"):
        (item,) = [a for a in data["assets"] if a["name"] == name]
        expected = f"{SITE}/releases/download/{tag}/{name}"
        size = item["size"]
        digest = item["digest"]
        if (
            item["browser_download_url"] != expected
            or item["state"] != "uploaded"
            or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest)
            or not 0 < size <= (16000 if name.endswith(".txt") else LIMIT)
        ):
            raise ValueError("Invalid installer metadata")
        pairs[name] = dict(url=expected, size=size, sha=digest[7:])
    result.update(name=asset_name(), size=pairs[asset_name()]["size"])
    return result, pairs


def fetch(client, entry, dest):
    url = entry["url"]
    for _ in range(4):
        u = urlsplit(url)
        if u.scheme != "https" or u.netloc not in HOSTS:
            raise ValueError("Unexpected download host")
        with client.stream("GET", url, follow_redirects=False) as response:
            if response.is_redirect:
                url = urljoin(url, response.headers["location"])
                continue
            response.raise_for_status()
            checksum = hashlib.sha256()
            with dest.open("xb") as stream:
                for block in response.iter_bytes(131072):
                    if stream.tell() + len(block) > entry["size"]:
                        raise ValueError("Unexpected download size")
                    stream.write(block)
                    checksum.update(block)
                if (
                    stream.tell() != entry["size"]
                    or checksum.hexdigest() != entry["sha"]
                ):
                    raise ValueError("Download integrity check failed")
            return
    raise ValueError("Too many redirects")


def check():
    with httpx.Client(timeout=12, trust_env=False, follow_redirects=False) as client:
        resp = client.get(API, headers={"Accept": "application/vnd.github+json"})
        resp.raise_for_status()
        return read_release(resp.json())


def public():
    with lock:
        return dict(state)


def app_root():
    return Path(sys.executable).resolve().parents[2 if MAC else 0]


def binary(root):
    return root / ("Contents/MacOS/Nortivation" if MAC else "Nortivation.exe")


def prepare(pairs, tag):
    root = app_root()
    if not valid_install(root):
        raise ValueError("Use the installed application")
    job = Path(tempfile.mkdtemp(prefix=".nortivation-update-", dir=root.parent))
    try:
        name = asset_name()
        meta = pairs[name]
        hashes = job / "SHA256SUMS.txt"
        with httpx.Client(timeout=60, trust_env=False) as client:
            fetch(client, pairs[hashes.name], hashes)
            lines = hashes.read_text(encoding="ascii").splitlines()
            if lines.count(meta["sha"] + "  " + name) != 1:
                raise ValueError("Manifest mismatch")
            fetch(client, meta, job / name)
        copy_bundle(root, job / "helper" / NAME)
        return job, tag, meta["sha"]
    except Exception:
        shutil.rmtree(job, ignore_errors=True)
        raise


def valid_install(root):
    if root.name != NAME or root.is_symlink() or not binary(root).is_file():
        return False
    if MAC:
        if any(f.name != "Contents" for f in root.iterdir()):
            return False
        return root.parent in (Path("/Applications"), Path.home() / "Applications")
    return (
        sys.platform == "win32"
        and root.parent == Path(os.environ["LOCALAPPDATA"]).resolve() / "Programs"
        and all(
            f.name in {"_internal", "Nortivation.exe"}
            or re.fullmatch(r"unins\d+\.(exe|dat|msg)", f.name, re.I)
            for f in root.iterdir()
        )
    )


def configure():
    if getattr(sys, "frozen", False) and sys.platform in ("win32", "darwin"):
        state.update(
            desktop=True,
            writable=valid_install(app_root())
            and os.access(app_root().parent, os.W_OK),
        )
        cleanup = threading.Timer(90, tidy)
        cleanup.daemon = True
        cleanup.start()

        def watch():
            while not shutdown.is_set():
                start("check")
                shutdown.wait(12 * 3600)

        threading.Thread(target=watch, daemon=True).start()


def start(action, tag=""):
    with lock:
        if (
            action not in {"check", "install"}
            or not state["desktop"]
            or state["status"] in ("checking", "downloading", "installing")
        ):
            return False
        if action == "install" and (
            state["status"] != "available"
            or tag != state["latest"]
            or not state["writable"]
        ):
            return False
        state.update(
            status="checking" if action == "check" else "downloading", error=""
        )
    threading.Thread(target=perform, args=(action, tag), daemon=True).start()
    return True


def perform(action, tag):
    global pending
    try:
        info, pairs = check()
        if action == "install" and info["latest"] == tag and pairs:
            pending = prepare(pairs, tag)
            with lock:
                state.update(status="installing")
            shutdown.set()
        else:
            with lock:
                state.update(**info, checked=int(time.time()))
    except Exception:
        with lock:
            state.update(
                status="error",
                error=(
                    "Could not verify or prepare this release. No files were replaced. Retry or use the downloads page."
                    if action == "install"
                    else "Update check unavailable. Try again later."
                ),
            )


def copy_bundle(source, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    if MAC:
        command("/usr/bin/ditto", source, dest)
    else:
        shutil.copytree(source, dest, symlinks=True)


def command(*args):
    subprocess.run(
        [str(a) for a in args],
        check=True,
        timeout=240,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def spawn(root, *args, profile=None):
    # PyInstaller must rediscover its libraries in the new installation directory.
    env = {k: v for k, v in os.environ.items() if not k.startswith(("_PYI_", "DYLD_"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    if profile is not None:
        env["NORTIVATION_HOME"] = str(profile)
    return subprocess.Popen(
        [str(binary(root)), *args],
        env=env,
        cwd=root.parent,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def backup(home):
    original = home / "planner.sqlite3"
    if not original.is_file():
        return
    folder = home / "backups"
    folder.mkdir(exist_ok=True, mode=0o700)
    fd, name = tempfile.mkstemp(
        prefix=time.strftime("before-%Y%m%d-%H%M%S-"), suffix=".sqlite3", dir=folder
    )
    os.close(fd)
    with (
        closing(sqlite3.connect(original, timeout=15)) as src,
        closing(sqlite3.connect(name)) as dest,
    ):
        src.backup(dest)
        if dest.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise ValueError("Backup did not pass integrity check")


def handoff(home):
    """Called after the old server has stopped. Installation runs from a separate copy."""
    job, tag, digest = pending
    backup(home)
    spawn(job / "helper" / NAME, "--finish-update", tag, digest)


def install(job, root):
    package = job / asset_name()
    if MAC:
        mount = job / "Volume"
        mount.mkdir()
        command(
            "/usr/bin/hdiutil",
            "attach",
            "-readonly",
            "-nobrowse",
            "-mountpoint",
            mount,
            package,
        )
        try:
            command("/usr/bin/codesign", "--verify", "--deep", "--strict", mount / NAME)
            copy_bundle(mount / NAME, root)
        finally:
            command("/usr/bin/hdiutil", "detach", mount)
        command("/usr/bin/codesign", "--verify", "--deep", "--strict", root)
    else:
        command(
            package,
            "/VERYSILENT",
            "/NORESTART",
            "/SP-",
            "/SUPPRESSMSGBOXES",
            "/NOCLOSEAPPLICATIONS",
            "/NORESTARTAPPLICATIONS",
            f"/DIR={root}",
        )


def smoke(job, root, tag):
    """Verify the replacement against a throwaway profile before reopening personal data."""
    probe = job / "trial"
    probe.mkdir(mode=0o700)
    (probe / "isolated-test").touch()
    proc = spawn(root, "--smoke-test", profile=probe)
    try:
        limit = time.monotonic() + 80
        while time.monotonic() < limit and proc.poll() is None:
            ready = probe / "ready"
            if ready.exists() and ready.stat().st_size:
                valid = ready.read_text().strip() == tag
                (probe / "stop").touch()
                if proc.wait(timeout=30) == 0 and valid:
                    return
                break
            time.sleep(0.2)
        raise RuntimeError("New runtime failed its health check")
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=10)


def swap(job, root, tag):
    old = job / "previous"
    for attempt in range(100):
        try:
            root.rename(old)
            break
        except PermissionError:
            if attempt == 99:
                raise
            time.sleep(0.2)
    try:
        install(job, root)
        smoke(job, root, tag)
    except Exception:
        if root.exists():
            root.rename(job / "failed")
        old.rename(root)
        raise


def finish(tag, digest):
    helper = app_root()
    job = helper.parents[1]
    root = job.parent / NAME
    if (
        not getattr(sys, "frozen", False)
        or helper != job / "helper" / NAME
        or not job.name.startswith(".nortivation-update-")
        or not valid_install(root)
        or version(tag) <= version("v" + VERSION)
    ):
        raise RuntimeError("Invalid upgrade location")
    package = job / asset_name()
    try:
        # The helper treats command line arguments as untrusted input.
        info, pairs = check()
        expected = pairs[package.name]
        if (
            info["latest"] != tag
            or expected["sha"] != digest
            or package.is_symlink()
            or package.stat().st_size != expected["size"]
        ):
            raise ValueError("Release changed")
        with package.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                raise ValueError("The download changed after verification")
        swap(job, root, tag)
        try:
            spawn(root)
        except Exception:
            root.rename(job / "failed")
            (job / "previous").rename(root)
            raise
    except Exception as exc:
        if not (job / "previous").exists() and binary(root).is_file():
            spawn(root)
            (job / "finished").touch()
            raise RuntimeError(
                "Update cancelled. The previous version has been reopened."
            ) from exc
        raise RuntimeError(
            "Update interrupted. Keep the backup and previous app in " + str(job)
        ) from exc
    # Never remove the previous bundle during error recovery.
    shutil.rmtree(job / "previous", ignore_errors=True)
    (job / "finished").touch()


def tidy():
    """Windows keeps the helper executable locked until its process exits."""
    root = app_root()
    if not valid_install(root):
        return
    for folder in root.parent.glob(".nortivation-update-*"):
        if (
            not folder.is_symlink()
            and (folder / "finished").is_file()
            and not (folder / "previous").exists()
            and (folder / "helper" / NAME).is_dir()
            and time.time() - folder.stat().st_mtime > 30
        ):
            shutil.rmtree(folder, ignore_errors=True)
