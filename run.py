import os

import uvicorn

if __name__ == "__main__":
    if os.name == "posix":
        os.umask(0o077)
    print("Northweek → http://127.0.0.1:8765", flush=True)
    uvicorn.run(
        "northweek.app:app",
        host="127.0.0.1",
        port=8765,
        access_log=False,
        proxy_headers=False,
    )
