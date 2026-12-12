"""Past winters' daily snow depth at the measuring stations -> history.json.

Past winters don't change, so this is run by hand once a year (after April), not by
the GitHub Action:   python build_history.py

Output: {"yllas": {"2010": [depth on 1 Oct 2010, 2 Oct, ...]}, "nendaz": {...},
         "nendaz-village": {...}}
Each winter has 212 slots, 1 Oct to 30 Apr, with 29 Feb left out so slots line up
between years. null = no reading.
"""
import csv, io, json, urllib.request
from datetime import date, timedelta
from pathlib import Path

from yllas_sensor import as_sensor, kolari, merge, readings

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


def meteoswiss(code):
    """Manual daily readings (total snow depth, hto000d0) from MeteoSwiss open data."""
    out = {}
    for part in ("historical", "recent"):
        raw = get(f"https://data.geo.admin.ch/ch.meteoschweiz.ogd-nime/{code}/ogd-nime_{code}_d_{part}.csv").decode("latin-1")
        for row in csv.DictReader(io.StringIO(raw), delimiter=";"):
            if row["hto000d0"]:
                d, m, y = row["reference_timestamp"][:10].split(".")
                out[f"{y}-{m}-{d}"] = float(row["hto000d0"])
    return out


def main():
    t = date.today()
    last = t.year - 1 if t.month >= 5 else t.year - 2      # latest finished winter
    nen = slf("NEN3")
    sensor = readings()          # Ylläs: the resort sensor where we have it, else Kolari shifted to match
    her = meteoswiss("her")      # Hérémence, 1,218 m: the village across the valley from Nendaz
    out = {"yllas": {}, "nendaz": {}, "nendaz-village": {}}
    for y in range(FIRST, last + 1):
        for key, days in (("yllas", merge(as_sensor(kolari(y)), sensor)), ("nendaz", nen), ("nendaz-village", her)):
            row = [None if days.get(d) is None else round(days[d]) for d in slots(y)]
            if sum(v is not None for v in row) >= 150:     # skip winters with big gaps
                out[key][str(y)] = row
    (ROOT / "history.json").write_text(json.dumps(out, separators=(",", ":")))
    for k, v in out.items():
        print(k, len(v), "winters:", ", ".join(v))


if __name__ == "__main__":
    main()
