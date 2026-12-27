"""Require the deployed release, protected sessions and a working database."""

import json
import os
import time
from urllib.error import URLError
from urllib.request import urlopen

BASE = "https://merchpilot-ashen.vercel.app/api/"
sha = os.environ["GITHUB_SHA"]
for attempt in range(12):
    try:
        with urlopen(BASE + "health", timeout=10) as response:
            release = response.headers.get("X-MerchPilot-Release")
            ok = json.load(response).get("ok")
        if ok and release == sha:
            with urlopen(BASE + "session", timeout=10) as response:
                session = json.load(response)
            if session.get("demo") is not False or session.get("role", "") is not None:
                raise SystemExit("Unexpected public session state")
            print(f"Verified production API and protected session at {sha[:12]}")
            break
    except (URLError, TimeoutError, ValueError):
        pass
    time.sleep(5)
else:
    raise SystemExit("Production API did not confirm the expected deployment")
