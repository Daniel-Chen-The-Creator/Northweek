"""Start the private local site and open it once the listener is ready."""

import os
import sys
import threading
import webbrowser

import uvicorn

URL = "http://127.0.0.1:8765"


class LocalServer(uvicorn.Server):
    async def startup(self, sockets=None):
        await super().startup(sockets=sockets)
        if (
            self.started
            and sys.stdout.isatty()
            and not os.getenv(
                "NORTIVATION_NO_BROWSER", os.getenv("NORTHWEEK_NO_BROWSER")
            )
        ):
            threading.Thread(target=webbrowser.open, args=(URL,), daemon=True).start()


if __name__ == "__main__":
    if os.name == "posix":
        os.umask(0o077)
    print("Nortivation → " + URL, flush=True)
    print("Keep this window open for reminders. Press Ctrl+C to stop.", flush=True)
    LocalServer(
        uvicorn.Config(
            "nortivation.app:app",
            host="127.0.0.1",
            port=8765,
            access_log=False,
            proxy_headers=False,
        )
    ).run()
