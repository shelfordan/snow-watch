"""Past winters' daily snow depth at the two measuring stations -> history.json.

Past winters don't change, so this is run by hand once a year (after April), not by
the GitHub Action:   python build_history.py

Output: {"yllas": {"2010": [depth on 1 Oct 2010, 2 Oct, ...]}, "nendaz": {...}}
Each winter has 212 slots, 1 Oct to 30 Apr, with 29 Feb left out so slots line up
between years. null = no reading.
"""
import csv, io, json, re, urllib.request
from datetime import date, timedelta
from pathlib import Path

FIRST = 2000
ROOT = Path(__file__).resolve().parent


def get(url, timeout=300):
    req = urllib.request.Request(url, headers={"User-Agent": "snow-watch/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def slots(y):
    d, out = date(y, 10, 1), []
    while d <= date(y + 1, 4, 30):
        if (d.month, d.day) != (2, 29):
            out.append(d.isoformat())
        d += timedelta(1)
    return out


def fmi(station, y):
    """FMI writes -1 for bare ground, NaN for no reading."""
    xml = get("https://opendata.fmi.fi/wfs?service=WFS&version=2.0.0&request=getFeature"
              "&storedquery_id=fmi::observations::weather::daily::simple"
              f"&fmisid={station}&parameters=snow&starttime={y}-10-01T00:00:00Z&endtime={y+1}-04-30T00:00:00Z").decode()
    rows = re.findall(r"<BsWfs:Time>([\d-]{10}).*?<BsWfs:ParameterValue>([^<]+)<", xml, re.S)
    return {d: max(0.0, float(v)) for d, v in rows if v != "NaN"}


def slf(station):
    raw = get(f"https://measurement-data.slf.ch/imis/data/by_station/{station}.csv")
    best = {}
    for row in csv.DictReader(io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8")):
        ts = row["measure_date"]
        try:
            hs = float(row["HS"])
        except (TypeError, ValueError):
            continue
        if not 0 <= hs <= 1500:
            continue
        off = abs(int(ts[11:13]) * 60 + int(ts[14:16]) - 720)
        if off <= 180 and (ts[:10] not in best or off < best[ts[:10]][0]):
            best[ts[:10]] = (off, hs)
    return {d: v[1] for d, v in best.items()}


def main():
    t = date.today()
    last = t.year - 1 if t.month >= 5 else t.year - 2      # latest finished winter
    nen = slf("NEN3")
    out = {"yllas": {}, "nendaz": {}}
    for y in range(FIRST, last + 1):
        for key, days in (("yllas", fmi(101913, y)), ("nendaz", nen)):
            row = [None if days.get(d) is None else round(days[d]) for d in slots(y)]
            if sum(v is not None for v in row) >= 180:     # skip winters with big gaps
                out[key][str(y)] = row
    (ROOT / "history.json").write_text(json.dumps(out, separators=(",", ":")))
    for k, v in out.items():
        print(k, len(v), "winters:", ", ".join(v))


if __name__ == "__main__":
    main()
