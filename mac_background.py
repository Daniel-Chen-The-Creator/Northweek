"""Optional per-user launchd job. Run only after a successful interactive setup."""

import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LABEL = "local.nortivation.planner"
LEGACY_LABEL = "local.northweek.planner"


def main():
    if sys.platform != "darwin" or sys.argv[1:] not in (["install"], ["remove"]):
        raise SystemExit("macOS only. Run python3 mac_background.py install or remove.")
    folder = Path.home() / "Library" / "LaunchAgents"
    file = folder / (LABEL + ".plist")
    legacy = folder / (LEGACY_LABEL + ".plist")
    domain = f"gui/{os.getuid()}"
    if sys.argv[1] == "remove":
        for path in (file, legacy):
            if path.exists():
                subprocess.run(["launchctl", "bootout", domain, str(path)], check=False)
                path.unlink()
        print("Nortivation startup removed. Your planner data was kept.")
        return
    python = ROOT / ".venv" / "bin" / "python"
    if not python.is_file():
        raise SystemExit("Run sh start.sh first.")
    if file.exists() or legacy.exists():
        raise SystemExit(
            "A planner startup job already exists. Run python3 mac_background.py remove before reinstalling."
        )
    paths = [
        "/usr/local/bin",
        "/opt/homebrew/bin",
        "/usr/bin",
        "/bin",
        "/usr/sbin",
        "/sbin",
    ]
    for name in ["node", "codex"]:
        tool = shutil.which(name)
        if tool:
            paths.insert(0, str(Path(tool).parent))
    job = {
        "Label": LABEL,
        "ProgramArguments": [str(python), str(ROOT / "run.py")],
        "WorkingDirectory": str(ROOT),
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 30,
        "EnvironmentVariables": {"PATH": ":".join(paths)},
    }
    folder.mkdir(exist_ok=True, parents=True)
    with file.open("xb") as f:
        plistlib.dump(job, f)
    subprocess.run(["launchctl", "bootstrap", domain, str(file)], check=True)
    print("Nortivation started. Open http://127.0.0.1:8765")


if __name__ == "__main__":
    main()
