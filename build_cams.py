"""Find the Ylläs Ski Resort's current YouTube live streams and write data/cams.json.

The resort occasionally restarts a stream, which gives it a new video id. This reads the
channel's public feed (newest first) and takes the newest video whose title matches each
cam. The page starts from hard-coded ids and swaps in whatever this file lists, so a
failed run just leaves the previous links in place. Never fails the build.
"""
import json
import pathlib
import re
import sys
import urllib.request
from datetime import datetime, timezone

# public channel feed (reachable from cloud servers, unlike the channel page); newest first
FEED = "https://www.youtube.com/feeds/videos.xml?channel_id=UCQLT4LXXR7FZM0J6u62hwyQ"
# cam key -> words that appear in that stream's title
KEYS = {
    "summit": ["huippu", "summit"],
    "gondola": ["gondol"],
    "chairlift": ["tuolihissi", "chairlift"],
    "sledging": ["lastenmaa", "sledg", "pulka"],
}
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36",
    "Accept-Language": "en-GB,en;q=0.8",
    "Cookie": "SOCS=CAI; CONSENT=YES+1",
}


def get(url):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def main():
    out = pathlib.Path("data/cams.json")
    entries = re.findall(r"<yt:videoId>([^<]+)</yt:videoId>.*?<title>([^<]*)</title>", get(FEED), flags=re.S)
    found = {}
    for vid, title in entries:  # newest first
        t = title.lower()
        if "ski resort" not in t:  # the live cams are titled "Ylläs Ski Resort | …"; skip bike-park clips etc.
            continue
        key = next((k for k, words in KEYS.items() if any(w in t for w in words)), None)
        if not key or key in found:
            continue
        try:  # if YouTube lets us see the watch page, skip streams that have clearly ended
            if '"isLiveNow":false' in get(f"https://www.youtube.com/watch?v={vid}"):
                continue
        except Exception:
            pass
        found[key] = vid
        print(f"{key}: {vid}  {title}")
    prev = {}
    if out.exists():
        try:
            prev = json.loads(out.read_text(encoding="utf-8")).get("yllas", {})
        except Exception:
            pass
    if not found:
        print("no live streams found; keeping previous links")
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"updated": datetime.now(timezone.utc).isoformat(timespec="minutes"),
                               "yllas": {**prev, **found}}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"build_cams failed: {e}")
    sys.exit(0)
