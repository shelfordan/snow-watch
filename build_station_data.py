"""Write data/slf-<CODE>.json for the static (GitHub Pages) site.

SLF's snow-station data can't be fetched from a browser, so the hourly GitHub
Action runs this and publishes the result next to index.html.
"""
import json
import sys
from pathlib import Path

import server

STATIONS = ["NEN3"]  # Nendaz – Combatzeline, 2,203 m

out = Path(__file__).resolve().parent / "data"
out.mkdir(exist_ok=True)
failed = False
for code in STATIONS:
    try:
        payload = server.slf_payload(code)
        (out / f"slf-{code}.json").write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
        print(code, "ok:", len(payload["daily"]), "days, now", payload["now"] and payload["now"]["hs"], "cm")
    except Exception as e:  # keep deploying the rest of the site even if SLF is down
        print(code, "FAILED:", e)
        failed = True
sys.exit(0)  # never block the deploy; the page falls back to modelled depth
