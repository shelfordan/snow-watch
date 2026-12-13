"""Collect each resort's own daily report (lifts / slopes open, resort snow depth) into data/resorts.json.

Ylläs  : snow depth from the yllas.fi homepage (resort sensor in Äkäslompolo), lift and slope
         status from the official slope map data on panoraama.com (Ylläsjärvi + Äkäslompolo sides).
Nendaz : the public Infosnow (APGSGA) snow report for Nendaz / 4 Vallées.

Each resort is fetched independently; a failure keeps that resort's previous entry.
Never fails the build.
"""
import html
import json
import pathlib
import re
import sys
import unicodedata
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import yllas_sensor

UA = {"User-Agent": "Mozilla/5.0 (compatible; snow-watch dashboard)"}
OUT = pathlib.Path("data/resorts.json")
ZONES = {"yllas": ("Europe/Helsinki", 2), "nendaz": ("Europe/Zurich", 1)}


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
        raw = r.read()
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", "replace")


def num(v):
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return None


def key(*parts):
    """Plain-ASCII key that ties a lift or slope in a report to the same one in skimap.json."""
    t = unicodedata.normalize("NFKD", "/".join(parts)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9/]+", "-", t.replace("'", "-")).strip("-").replace("-/", "/").replace("/-", "/")


def yllas():
    page = get("https://yllas.fi/")
    i = page.index('"weatherdataFromAPI":') + len('"weatherdataFromAPI":')
    wx, _ = json.JSONDecoder().raw_decode(page[i:])
    sd = wx.get("snowdepth", {})
    status = {}   # every named lift and numbered slope, for the ski map
    lifts_open, lifts_total, slopes_open, slopes_total, open_lifts, stamps = 0, 0, 0, 0, [], []
    for side, prefix in (("isoyllas", "iy"), ("yllasski", "ys")):
        js = get(f"https://www.panoraama.com/yllas/huolto/{side}_scripti.php?vmu=8")
        v = dict(re.findall(r"var\s+(\w+)\s*=\s*'([^']*)'", js))
        if v.get("paivitysaika"):
            stamps.append(v["paivitysaika"])
        for k, name in v.items():
            m = re.fullmatch(prefix + r"_(\d+)_hi_nimi", k)
            if m and name.strip():
                is_open = v.get(f"{prefix}_{m.group(1)}_hi_avoinna", "").lower() == "avoinna"
                status[key("lift", prefix, name)] = is_open
                lifts_total += 1
                if v.get(f"{prefix}_{m.group(1)}_hi_avoinna", "").lower() == "avoinna":
                    lifts_open += 1
                    open_lifts.append(name.strip())
            m = re.fullmatch(prefix + r"_(\d+)_nimi", k)
            if m and name.strip():
                length = v.get(f"{prefix}_{m.group(1)}_pituus", "").lower()
                if length or prefix == "ys":   # rows without a length on this side are summer bike trails
                    status.setdefault(key("run", v.get(f"{prefix}_{m.group(1)}", "")), v.get(f"{prefix}_{m.group(1)}_avoinna", "").lower() == "avoinna")
                if "siirtym" in length or not re.search(r"\d", length):   # skip transfer routes and play areas
                    continue
                slopes_total += 1
                if v.get(f"{prefix}_{m.group(1)}_avoinna", "").lower() == "avoinna":
                    slopes_open += 1
    depth = num(sd.get("Ski_Resort_Akaslompolo"))
    return {
        "source": "Ylläs Ski Resort (yllas.fi, official slope map)",
        "link": "https://ski.yllas.fi/en/",
        "updated": max(stamps, key=lambda s: datetime.strptime(s, "%d.%m.%Y %H:%M")) if stamps else None,
        "depth": {"cm": depth, "where": "resort sensor, Äkäslompolo", "time": sd.get("Ski_Resort_Akaslompolo_ts")} if depth is not None else None,
        "lifts": {"open": lifts_open, "total": lifts_total, "names": open_lifts},
        "slopes": {"open": slopes_open, "total": slopes_total},
        "status": status,
    }


def nendaz():
    page = get("https://www.infosnow.ch/~apgmontagne/?lang=en&pid=36&tab=web-wi")
    t = re.sub(r"<script.*?</script>|<style.*?</style>", "", page, flags=re.S)
    t = re.sub(r'<img[^>]*/data/status/\d+/(\d+)\.gif[^>]*>', r"|@S\1|", t)
    t = re.sub(r'<img[^>]*/data/anlage/\d+/\d+\.gif[^>]*>', "|", t)
    t = html.unescape(re.sub(r"<[^>]+>", "|", t))
    toks = [re.sub(r"\s+", " ", x).strip() for x in t.split("|") if x.strip()]
    updated = next((m.group(1) for x in toks if (m := re.match(r"Last changes:\s*(.+)", x))), None)

    # snow table: name, "1400 m", "15 cm", "0 cm"
    snow = {}
    for j in range(len(toks) - 3):
        if re.fullmatch(r"\d+ m", toks[j + 1]) and re.fullmatch(r"-?\d+ cm", toks[j + 2]) and re.fullmatch(r"-?\d+ cm", toks[j + 3]):
            snow.setdefault(toks[j], {"elev": int(toks[j + 1][:-2]), "cm": int(toks[j + 2][:-3]), "fresh": int(toks[j + 3][:-3])})
    aval = None
    if "Avalanche level" in toks:
        aval = toks[toks.index("Avalanche level") + 1]

    # facility lists: region header tokens, then repeated (@S<status>, name); status 1 = open
    lifts_hdr = next(k for k, x in enumerate(toks) if x.startswith("Lifts ("))
    slopes_hdr = next(k for k, x in enumerate(toks) if x.startswith("Slopes ("))
    regions = {"Mont Fort", "Verbier", "Savoleyres", "Bruson", "Nendaz", "Thyon", "Veysonnaz"}
    status, area = {}, ""   # all of 4 Vallées, for the ski map
    lifts, on = [], False
    k = lifts_hdr + 1
    while k < slopes_hdr:
        x = toks[k]
        if x.startswith("@S"):
            status[key("lift", area, toks[k + 1])] = x[2:] == "1"
            if on:
                lifts.append((toks[k + 1], x[2:] == "1"))
            k += 2
            continue
        if x in regions:
            on, area = x == "Nendaz", x
        k += 1
    slopes, on, area = [], False, ""
    k = slopes_hdr + 1
    while k < len(toks):
        x = toks[k]
        if x.startswith("@S"):
            if area:
                status[key("run", area, toks[k + 1])] = x[2:] == "1"
            if on:
                slopes.append((toks[k + 1], x[2:] == "1"))
            k += 2
            continue
        if x.endswith(": Slopes") or x.endswith(": Freeride slopes"):
            on, area = x == "Nendaz: Slopes", x.split(":")[0]
        elif x.startswith("Connection slopes"):
            area = ""
        elif on and not x.startswith("@S") and (x.startswith("Legend") or x.startswith("Hiking") or x.startswith("Cross")):
            break
        k += 1
    if not lifts:
        raise ValueError("no Nendaz lifts parsed")
    village = snow.get("Nendaz")
    top = snow.get("Mont-Fort")
    return {
        "source": "Infosnow / APGSGA snow report for Nendaz",
        "link": "https://www.infosnow.ch/~apgmontagne/?lang=en&pid=36&tab=web-wi",
        "updated": updated,
        "depth": {"cm": village["cm"], "fresh": village["fresh"], "where": f"Nendaz {village['elev']:,} m"} if village else None,
        "top": {"cm": top["cm"], "where": f"Mont-Fort {top['elev']:,} m (top of 4 Vallées)"} if top else None,
        "avalanche": aval,
        "lifts": {"open": sum(o for _, o in lifts), "total": len(lifts), "names": [n for n, o in lifts if o]},
        "slopes": {"open": sum(o for _, o in slopes), "total": len(slopes)},
        "status": status,
    }


def local_now(key):
    name, winter_offset = ZONES[key]
    try:
        tz = ZoneInfo(name)
    except Exception:   # Windows Python ships without a time zone database
        tz = timezone(timedelta(hours=winter_offset))
    return datetime.now(tz)


def add_times(d, prev, local):
    """Stamp when the report was read, and keep the last count taken while the lifts were running.

    Nendaz marks every lift closed once they stop for the day, so a report read in the
    evening says 0 open. `closedHours` + `lastOpen` let the page show the daytime count."""
    mins = local.hour * 60 + local.minute
    d["fetched"] = local.astimezone(timezone.utc).isoformat(timespec="minutes")
    d["closedHours"] = not 9 * 60 <= mins < 15 * 60 + 30
    if d["closedHours"]:
        last = prev.get("lastOpen")
    elif d["lifts"]["open"]:
        last = {"at": d["fetched"], "lifts": d["lifts"], "slopes": d["slopes"], "status": d.get("status")}
    else:
        last = None   # shut during the day: a genuine 0
    if last:
        d["lastOpen"] = last
    return d


def main():
    data = {}
    if OUT.exists():
        try:
            data = json.loads(OUT.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    for key, fn in (("yllas", yllas), ("nendaz", nendaz)):
        try:
            data[key] = add_times(fn(), data.get(key, {}), local_now(key))
            d = data[key]
            print(f"{key}: lifts {d['lifts']['open']}/{d['lifts']['total']}, slopes {d['slopes']['open']}/{d['slopes']['total']}, depth {d['depth']}")
        except Exception as e:
            print(f"{key} failed: {e!r}")
    try:
        dep = data.get("yllas", {}).get("depth") or {}
        yllas_sensor.log(dep.get("cm"), dep.get("time"))
    except Exception as e:
        print(f"Ylläs sensor log failed: {e!r}")
    data["generated"] = datetime.now(timezone.utc).isoformat(timespec="minutes")
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"build_resorts failed: {e!r}")
    sys.exit(0)
