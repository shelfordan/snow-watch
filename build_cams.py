"""Find the Ylläs Ski Resort's current YouTube live streams and write data/cams.json.

The resort occasionally restarts a stream, which gives it a new video id. The page
starts from hard-coded ids and swaps in whatever this file lists, so a failed run
just leaves the previous links in place. Never fails the build.
"""
import json
import pathlib
import re
import sys
import urllib.request
from datetime import datetime, timezone

CHANNEL = "https://www.youtube.com/@yllasskisouth/streams"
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
    page = get(CHANNEL)
    ids = list(dict.fromkeys(re.findall(r'"videoId":"([A-Za-z0-9_-]{11})"', page)))[:15]
    found = {}
    for vid in ids:
        try:
            meta = json.loads(get(f"https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v={vid}&format=json"))
            title = meta.get("title", "").lower()
            key = next((k for k, words in KEYS.items() if any(w in title for w in words)), None)
            if not key or key in found:
                continue
            watch = get(f"https://www.youtube.com/watch?v={vid}")
            if '"isLiveNow":true' in watch and '"playableInEmbed":true' in watch:
                found[key] = vid
                print(f"{key}: {vid}  {meta.get('title')}")
        except Exception as e:  # one bad video shouldn't stop the rest
            print(f"skip {vid}: {e}")
    if not found:
        print("no live streams found; keeping previous links")
        return
    prev = {}
    if out.exists():
        try:
            prev = json.loads(out.read_text(encoding="utf-8")).get("yllas", {})
        except Exception:
            pass
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"updated": datetime.now(timezone.utc).isoformat(timespec="minutes"),
                               "yllas": {**prev, **found}}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"build_cams failed: {e}")
    sys.exit(0)
