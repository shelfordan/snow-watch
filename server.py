"""Snow Watch local server.

Serves the site and adds one endpoint, /api/slf/<STATION>, which returns daily
measured snow depth from the Swiss SLF IMIS network. SLF's data can't be read
directly from a browser (no CORS, 24 MB archive), so this condenses it:

  * archive  https://measurement-data.slf.ch/imis/data/by_station/<CODE>.csv
             (30-min data since install; refreshed at most every 6 hours)
  * live     https://measurement-api.slf.ch/public/api/imis/station/<CODE>/measurements
             (last 7 days; refreshed at most every 10 minutes)

Run:  python server.py   ->  http://localhost:8765
"""
import csv, io, json, re, time, urllib.request
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

PORT = 8765
ROOT = Path(__file__).resolve().parent
CACHE = ROOT / ".cache"
CACHE.mkdir(exist_ok=True)
KEEP_FROM = "2024-09-01"          # trim history to the seasons the page compares
ARCHIVE_TTL = 6 * 3600
LIVE_TTL = 10 * 60
STATIONS = {}                      # filled lazily from the SLF station list
UA = {"User-Agent": "snow-watch-local/1.0"}


def fetch(url, timeout=60):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def station_meta(code):
    if not STATIONS:
        for s in json.loads(fetch("https://measurement-api.slf.ch/public/api/imis/stations")):
            STATIONS[s["code"]] = {k: s.get(k) for k in ("code", "label", "lat", "lon", "elevation")}
    return STATIONS.get(code)


def daily_from_archive(code):
    """Snow depth (HS, cm) per day, taken at the reading closest to 12:00 UTC."""
    path = CACHE / f"{code}_daily.json"
    if path.exists() and time.time() - path.stat().st_mtime < ARCHIVE_TTL:
        return json.loads(path.read_text())
    raw = fetch(f"https://measurement-data.slf.ch/imis/data/by_station/{code}.csv", timeout=180)
    best = {}  # date -> (distance from noon in minutes, hs, ta)
    for row in csv.DictReader(io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8")):
        ts = row["measure_date"]
        day = ts[:10]
        if day < KEEP_FROM:
            continue
        try:
            hs = float(row["HS"])
        except (TypeError, ValueError):
            continue
        if hs < 0 or hs > 1500:
            continue
        mins = abs(int(ts[11:13]) * 60 + int(ts[14:16]) - 12 * 60)
        if day not in best or mins < best[day][0]:
            best[day] = (mins, round(hs, 1))
    daily = {d: v[1] for d, v in sorted(best.items())}
    path.write_text(json.dumps(daily))
    return daily


def live(code):
    """Latest reading, plus a noon depth for each recent day (the archive lags by a few days)."""
    path = CACHE / f"{code}_live7.json"
    if path.exists() and time.time() - path.stat().st_mtime < LIVE_TTL:
        return json.loads(path.read_text())
    rows = json.loads(fetch(f"https://measurement-api.slf.ch/public/api/imis/station/{code}/measurements?period_in_days=7"))
    rows = sorted((r for r in rows if r.get("HS") is not None and 0 <= r["HS"] <= 1500), key=lambda r: r["measure_date"])
    best = {}
    for r in rows:
        ts = r["measure_date"]
        mins = abs(int(ts[11:13]) * 60 + int(ts[14:16]) - 12 * 60)
        if mins <= 180 and (ts[:10] not in best or mins < best[ts[:10]][0]):
            best[ts[:10]] = (mins, round(r["HS"], 1))
    data = {"now": rows[-1] if rows else None, "daily": {d: v[1] for d, v in best.items()}}
    path.write_text(json.dumps(data))
    return data


def slf_payload(code):
    """What the page reads: station info, latest reading and daily snow depth."""
    meta = station_meta(code)
    if not meta:
        return None
    daily = daily_from_archive(code)
    recent = live(code)
    now = recent["now"]
    daily.update(recent["daily"])
    if now:  # today's latest reading overrides the archive for today
        daily[now["measure_date"][:10]] = round(now["HS"], 1)
    daily = dict(sorted(daily.items()))
    return {
        "source": "SLF IMIS (WSL Institute for Snow and Avalanche Research)",
        "station": meta,
        "now": {"time": now["measure_date"], "hs": now["HS"], "ta": now.get("TA_30MIN_MEAN")} if now else None,
        "daily": daily,
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(ROOT), **kw)

    def do_GET(self):
        m = re.fullmatch(r"/api/slf/([A-Z0-9]{3,5})", self.path.split("?")[0])
        if not m:
            return super().do_GET()
        code = m.group(1)
        try:
            payload = slf_payload(code)
            if not payload:
                return self._json(404, {"error": f"unknown SLF station {code}"})
            self._json(200, payload)
        except Exception as e:  # network trouble upstream: tell the page, don't crash
            self._json(502, {"error": str(e)})

    def _json(self, status, obj):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        if "/api/" in (args[0] if args else ""):
            super().log_message(fmt, *args)


if __name__ == "__main__":
    print(f"Snow Watch on http://localhost:{PORT}")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
