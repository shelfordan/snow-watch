"""Snow depth at the Ylläs resort sensor (north side of the fell, 400 m) as a daily series.

yllas.fi only publishes the current reading, so the series is put together from:
  * yllas-sensor.json       readings recovered from archived copies of yllas.fi (2022 on)
  * data/yllas-sensor.json  readings this site has logged itself, one per day
  * the FMI gauge at Kolari Kattilamaa, 20 km south, for days with no reading, plus the
    difference seen between the two, averaged over the four winters 2022/23 to 2025/26
    (January: 19, 6, 17 and 6 cm). It grows a lot in spring because Kolari melts far earlier.
"""
import json
import re
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SEED, LOG = ROOT / "yllas-sensor.json", ROOT / "data" / "yllas-sensor.json"
KOLARI = 101913
# day of winter (0 = 1 Oct) -> sensor minus Kolari, cm
GAP = [(31, 0), (45, 2), (75, 5), (106, 12), (136, 17), (165, 28), (196, 48), (212, 48)]


def gap(day):
    d = date.fromisoformat(day)
    n = (d - date(d.year if d.month > 9 else d.year - 1, 10, 1)).days
    if n <= GAP[0][0]:
        return 0
    for (a, x), (b, y) in zip(GAP, GAP[1:]):
        if n <= b:
            return x + (y - x) * (n - a) / (b - a)
    return GAP[-1][1]


def kolari(y, end=None):
    """Daily depth for the winter starting in year y. FMI writes -1 for bare ground, NaN for no reading."""
    url = ("https://opendata.fmi.fi/wfs?service=WFS&version=2.0.0&request=getFeature"
           "&storedquery_id=fmi::observations::weather::daily::simple"
           f"&fmisid={KOLARI}&parameters=snow&starttime={y}-10-01T00:00:00Z&endtime={end or f'{y+1}-04-30'}T00:00:00Z")
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "snow-watch/1.0"}), timeout=60) as r:
        xml = r.read().decode()
    rows = re.findall(r"<BsWfs:Time>([\d-]{10}).*?<BsWfs:ParameterValue>([^<]+)<", xml, re.S)
    return {d: max(0.0, float(v)) for d, v in rows if v != "NaN"}


def as_sensor(days):
    # bare ground at Kolari before February means (nearly) bare at the sensor too
    return {d: round(v + (gap(d) if v > 0 or d[5:7] in ("03", "04") else 0)) for d, v in days.items()}


def merge(fill, measured):
    """Readings where we have them; other days follow Kolari, nudged to meet the nearest readings (within 3 weeks)."""
    n = lambda d: date.fromisoformat(d).toordinal()
    known = [(n(d), measured[d] - fill[d]) for d in sorted(measured) if d in fill]
    out = {}
    for d, v in fill.items():
        a = [(n(d) - k, r) for k, r in known if 0 <= n(d) - k <= 21][-1:]
        b = [(k - n(d), r) for k, r in known if 0 <= k - n(d) <= 21][:1]
        if a and b:
            w = b[0][0] / ((a[0][0] + b[0][0]) or 1)
            r = a[0][1] * w + b[0][1] * (1 - w)
        else:
            r = sum(x[1] * (1 - x[0] / 22) for x in a + b)
        out[d] = max(0, round(v + (r if v > 0 else 0)))
    return {**out, **measured}


def readings():
    out = json.loads(SEED.read_text(encoding="utf-8"))
    if LOG.exists():
        try:
            out.update(json.loads(LOG.read_text(encoding="utf-8")).get("measured", {}))
        except ValueError:
            pass
    return out


def log(cm, when):
    """Add today's reading and rewrite data/yllas-sensor.json for the page."""
    measured = readings()
    old = {}
    if LOG.exists():
        try:
            old = json.loads(LOG.read_text(encoding="utf-8"))
        except ValueError:
            pass
    now = old.get("now")
    if cm is not None and when:
        measured[when[:10]] = cm
        now = {"hs": cm, "time": when}
    fill = {}
    t = date.today()
    y = t.year if t.month >= 9 else t.year - 1
    try:
        fill.update(as_sensor(kolari(y - 1)))
        if t >= date(y, 10, 1):
            fill.update(as_sensor(kolari(y, t.isoformat())))
    except Exception as e:
        print("Kolari fill-in failed, keeping the previous one:", e)
        fill = {}
    daily = merge(fill, measured) if fill else {**old.get("daily", {}), **measured}
    LOG.parent.mkdir(exist_ok=True)
    LOG.write_text(json.dumps({"now": now, "daily": dict(sorted(daily.items())), "measured": dict(sorted(measured.items()))},
                              separators=(",", ":")), encoding="utf-8")
