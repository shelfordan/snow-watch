"""Build a self-contained snapshot of Snow Watch for publishing.

Published Claude pages can't call other websites, so this collects everything
the page would fetch live into  snapshot.json  plus camera stills in  cams/.
The page uses the snapshot automatically when it isn't served from localhost.

Run:  python build_snapshot.py
"""
import gzip, json, re, time, urllib.parse, urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from xml.etree import ElementTree as ET

import server  # SLF helpers (archive + live)

ROOT = Path(__file__).resolve().parent
CAMS = ROOT / "cams"
CAMS.mkdir(exist_ok=True)
UA = {"User-Agent": "snow-watch-snapshot/1.0"}

RESORTS = [
    dict(id="yllas", day_utc=(8.5, 11.5), lat=67.6035, lon=24.1530, tz="Europe/Helsinki", elev=dict(village=230, summit=700),
         station=dict(type="fmi", fmisid=101913),
         cams=[("C14544", "C1454408", "YLLÄS FELL", "Ylläs landscape"),
               ("C14544", "C1454407", "SLOPE", "Scenic-road slope"),
               ("C14501", "C1450107", "ÄKÄSLOMPOLO", "Äkäslompolo landscape"),
               ("C14544", "C1454405", "AURORA CAM", "Northern-lights camera"),
               ("C14501", "C1450101", "RD 940 N", "Road 940 north")]),
    dict(id="nendaz", day_utc=(7.5, 15.5), lat=46.1870, lon=7.2970, tz="Europe/Zurich", elev=dict(village=1365, summit=2200),
         station=dict(type="slf", code="NEN3"),
         cams=[("greppon-blanc", None, "GREPPON BLANC", "Greppon Blanc 360°, 2,700 m"),
               ("combatseline", None, "COMBATSELINE", "Combatseline 360°, 2,200 m"),
               ("siviez", None, "SIVIEZ", "Siviez 360°, 1,730 m")]),
]


def get(url, timeout=90):
    req = urllib.request.Request(url, headers={**UA, "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read()
        return gzip.decompress(body) if r.headers.get("Content-Encoding") == "gzip" else body


def getj(url):
    return json.loads(get(url))


def iso(d):
    return d.isoformat()


def noon_only(j):
    """Archive hourly data: the page only reads the 12:00 value, so drop the rest."""
    if j and "hourly" in j:
        h = j["hourly"]
        keep = [i for i, t in enumerate(h["time"]) if t.endswith("T12:00")]
        j["hourly"] = {k: [v[i] for i in keep] for k, v in h.items()}
    return j


def weather(r, elev, today):
    sy = today.year if today.month >= 9 else today.year - 1
    this_start, last_start, last_end = f"{sy}-10-01", f"{sy-1}-10-01", f"{sy}-04-30"
    base = f"latitude={r['lat']}&longitude={r['lon']}&elevation={elev}&timezone={urllib.parse.quote(r['tz'])}"
    daily = "snowfall_sum,temperature_2m_max,temperature_2m_min,weather_code"
    arch_end = iso(today - timedelta(days=6))
    trip_s, trip_e = last_start, last_end  # trips are set in the page; snapshot covers last season
    fc = getj(f"https://api.open-meteo.com/v1/forecast?{base}&current=temperature_2m,apparent_temperature,weather_code,snowfall,snow_depth,wind_speed_10m,wind_gusts_10m,cloud_cover,visibility,is_day,relative_humidity_2m&hourly=snow_depth,freezing_level_height&daily={daily},sunrise,sunset,precipitation_probability_max&past_days=14&forecast_days=8")
    a_this = noon_only(getj(f"https://archive-api.open-meteo.com/v1/archive?{base}&start_date={this_start}&end_date={arch_end}&daily={daily}&hourly=snow_depth")) if arch_end > this_start else None
    a_last = noon_only(getj(f"https://archive-api.open-meteo.com/v1/archive?{base}&start_date={trip_s}&end_date={trip_e}&daily={daily}&hourly=snow_depth"))
    return dict(fc=fc, archThis=a_this, archLast=a_last), (last_start, last_end, this_start)


def fmi_daily(fmisid, start, end):
    url = ("https://opendata.fmi.fi/wfs?service=WFS&version=2.0.0&request=getFeature"
           "&storedquery_id=fmi::observations::weather::daily::simple"
           f"&fmisid={fmisid}&parameters=snow&starttime={start}T00:00:00Z&endtime={end}T00:00:00Z")
    out = {}
    for el in ET.fromstring(get(url)).iter("{http://xml.fmi.fi/schema/wfs/2.0}BsWfsElement"):
        t = el.find("{http://xml.fmi.fi/schema/wfs/2.0}Time").text
        try:
            v = float(el.find("{http://xml.fmi.fi/schema/wfs/2.0}ParameterValue").text)
        except (TypeError, ValueError):
            continue
        if v >= 0:
            out[t[:10]] = v
    return out


def station(r, last_start, this_start, today):
    s = r["station"]
    if s["type"] == "fmi":
        daily = {**fmi_daily(s["fmisid"], last_start, "2026-04-30"), **fmi_daily(s["fmisid"], this_start, iso(today))}
        last = max(daily) if daily else None
        return dict(daily=daily, now=dict(hs=daily[last], date=last) if last else None)
    daily = server.daily_from_archive(s["code"])
    meta = server.station_meta(s["code"])
    now = server.live(s["code"])
    if now:
        daily[now["measure_date"][:10]] = round(now["HS"], 1)
    return dict(daily=daily, label=meta["label"], elev=meta["elevation"], lat=meta["lat"], lon=meta["lon"],
                now=dict(hs=now["HS"], date=now["measure_date"][:10], time=now["measure_date"]) if now else None)


def pick_frame(frames, noon_utc, day_utc):
    """frames: [(utc datetime, url)]. In daylight use the newest frame (hourly
    refresh shows the latest view); in the dark use the one nearest midday today."""
    newest = max(frames)
    lo, hi = day_utc
    if lo <= newest[0].hour + newest[0].minute / 60 < hi and newest[0].date() == noon_utc.date():
        return newest
    todays = [f for f in frames if abs((f[0] - noon_utc).total_seconds()) < 9 * 3600]
    return min(todays or frames, key=lambda f: abs((f[0] - noon_utc).total_seconds()))


def cams(r, today):
    out = []
    noon_utc = datetime(today.year, today.month, today.day, 11 if r["tz"] == "Europe/Zurich" else 10, 15, tzinfo=timezone.utc)
    for st, preset, name, label in r["cams"]:
        try:
            if preset:  # Digitraffic: use the image history to find the midday frame
                hist = getj(f"https://tie.digitraffic.fi/api/weathercam/v1/stations/{st}/history")
                h = next(p for p in hist["presets"] if p["id"] == preset)["history"]
                frames = [(datetime.fromisoformat(x["lastModified"].replace("Z", "+00:00")), x["imageUrl"]) for x in h]
            else:       # Roundshot panorama: structure.json lists recent stills
                d = getj(f"https://nendaz.roundshot.com/{st}/structure.json")
                frames = [(datetime.fromtimestamp(i["datetime"], timezone.utc), i["structure"]["quarter"]["url_full"]) for i in d["images"]]
            when, url = pick_frame(frames, noon_utc, r["day_utc"])
            fn = f"cams/{r['id']}-{(preset or st).lower()}.jpg"
            (ROOT / fn).write_bytes(get(url))
            out.append(dict(name=name, label=label, file=fn, time=when.isoformat(), pano=preset is None))
            print("  cam", name, when.isoformat())
        except Exception as e:
            print("  cam failed", name, e)
    return out


def main():
    today = date.today()
    snap = dict(today=iso(today), built=datetime.now(timezone.utc).isoformat(timespec="minutes"), data={}, stations={}, cams={})
    for r in RESORTS:
        print(r["id"])
        for lvl, elev in r["elev"].items():
            d, (last_start, last_end, this_start) = weather(r, elev, today)
            for k, v in d.items():
                snap["data"][f"{r['id']}|{lvl}|{k}"] = v
            time.sleep(0.3)
        snap["stations"][r["id"]] = station(r, last_start, this_start, today)
        snap["cams"][r["id"]] = cams(r, today)
    (ROOT / "snapshot.json").write_text(json.dumps(snap, separators=(",", ":")), encoding="utf-8")
    print("snapshot.json", round((ROOT / "snapshot.json").stat().st_size / 1024), "KB")


if __name__ == "__main__":
    main()
