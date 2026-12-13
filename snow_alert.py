"""Send a phone message through ntfy.sh when a lot of snow falls at either resort.

Runs with every data refresh. The channel name is the NTFY_TOPIC repository secret: anyone who
knows it can read the messages (and post to it), so never write it in this public repository.

"A lot" is a rise in measured depth within 24 hours:
  Nendaz slopes 20 cm  about 5 messages a winter on the station's 2010-2026 readings
  Ylläs         10 cm  about 3 a winter; snow there comes in smaller amounts
After a message the count starts again from that depth, so one snowfall isn't announced twice.

Try it:  NTFY_TOPIC=your-channel python snow_alert.py --test
"""
import json
import os
import statistics
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

STATE = Path(".cache/alerts.json")      # kept between GitHub runs together with the rest of .cache
PLACES = {
    "nendaz": {"name": "Nendaz", "limit": 20, "where": "on the slopes at 2,203 m"},
    "yllas": {"name": "Ylläs", "limit": 10, "where": "at the resort sensor, 400 m"},
}
DAY = timedelta(hours=24)


def depth_at(series, t, window):
    """Middle reading of the `window` before t, or None when there are too few to trust (one odd reading can't decide)."""
    got = [cm for when, cm in series if t - window < when <= t]
    return statistics.median_low(got) if len(got) >= 2 else None


def new_snow(series, now, last, window):
    """(rise in cm, depth now) over 24 hours, or since the last message when that was more recent."""
    depth = depth_at(series, now, window)
    if last and now - last["t"] < DAY:
        before = last["cm"]
    else:
        before = depth_at(series, now - DAY, window)
    return None if depth is None or before is None else (depth - before, depth)


def nendaz_series():
    req = urllib.request.Request("https://measurement-api.slf.ch/public/api/imis/station/NEN3/measurements?period_in_days=7",
                                 headers={"User-Agent": "snow-watch/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        rows = json.loads(r.read())
    return sorted((datetime.fromisoformat(x["measure_date"].replace("Z", "+00:00")), x["HS"]) for x in rows
                  if x.get("HS") is not None and 0 <= x["HS"] <= 1500)


def yllas_series(state, now):
    """The resort only publishes the current depth, so keep our own three-day list."""
    kept = {t: cm for t, cm in state.get("readings", []) if now - datetime.fromisoformat(t) < timedelta(hours=72)}
    d = json.loads(Path("data/resorts.json").read_text(encoding="utf-8")).get("yllas", {}).get("depth") or {}
    if d.get("cm") is not None and d.get("time"):
        kept[d["time"]] = d["cm"]
    state["readings"] = sorted(kept.items())
    return sorted((datetime.fromisoformat(t), cm) for t, cm in kept.items())


def send(title, message):
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic:
        print("  no channel set, so nothing was sent")
        return False
    body = json.dumps({"topic": topic, "title": title, "message": message, "tags": ["snowflake"]}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request("https://ntfy.sh/", data=body, headers={"Content-Type": "application/json"}), timeout=30) as r:
            return r.status == 200
    except Exception as e:
        print("  sending failed:", type(e).__name__, getattr(e, "code", ""))
        return False


def main():
    now = datetime.now(timezone.utc)
    try:
        state = json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        state = {}
    print("Snow alert, channel", "set" if os.environ.get("NTFY_TOPIC") else "NOT set")
    for key, p in PLACES.items():
        st = state.setdefault(key, {})
        try:
            series = nendaz_series() if key == "nendaz" else yllas_series(st, now)
            last = {"t": datetime.fromisoformat(st["last"]["t"]), "cm": st["last"]["cm"]} if st.get("last") else None
            got = new_snow(series, now, last, timedelta(hours=3))
            if not got:
                print(f"  {p['name']}: not enough recent readings")
                continue
            rise, depth = got
            print(f"  {p['name']}: {rise:+.0f} cm, now {depth:.0f} cm (message at {p['limit']})")
            if rise < p["limit"]:
                continue
            if not 7 <= now.hour < 22:
                print("  waiting for the morning")
                continue
            since = "since the last alert" if last and now - last["t"] < DAY else "in the last 24 hours"
            if send(f"{rise:.0f} cm of new snow in {p['name']}", f"Up {rise:.0f} cm {since}. Now {depth:.0f} cm deep {p['where']}."):
                st["last"] = {"t": now.isoformat(timespec="minutes"), "cm": depth}
                print("  sent")
        except Exception as e:
            print(f"  {p['name']} skipped: {e!r}")
    STATE.parent.mkdir(exist_ok=True)
    STATE.write_text(json.dumps(state), encoding="utf-8")


if __name__ == "__main__":
    if "--test" in sys.argv:
        print("sent" if send("Snow Watch is connected", "This is a test. You'll get a message here after a big snowfall: 20 cm in a day in Nendaz, or 10 cm in Ylläs.") else "not sent")
    else:
        try:
            main()
        except Exception as e:      # an alert problem must never stop the site from updating
            print("snow_alert failed:", repr(e))
