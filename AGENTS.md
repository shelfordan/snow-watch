# Notes for AI coding agents

Snow Watch is a pixel-art snow dashboard comparing Ylläs (Finnish Lapland) with Nendaz and Verbier (4 Vallées, Switzerland), built to follow the snow before two ski trips. Read `README.md` for the data sources. This file covers how to work on it safely.

## Ground rules

- **`main` is live.** Every push to `main` deploys the public site within a minute. Work on a branch and open a pull request. Never push to `main` or force-push.
- **No secrets in the repo.** It is public. The phone-alert channel name exists only as the `NTFY_TOPIC` Actions secret: never write it in code, logs or docs.
- **No personal details.** Names, emails and similar stay out of code, commits and requests to outside services. The trip dates in `SHARED_TRIPS` are there on purpose.
- **Respect the data sources.** Follow each site's robots.txt (`nendaz.ch/mycity/ajax/` is disallowed), send a plain `User-Agent`, and keep request rates low. Credit sources in the footer.
- **Original art only.** All pixel art is drawn in code. Don't add copied characters, logos or brand styles.

## How it fits together

- `index.html`: the whole site (HTML, CSS and JS in one file, no framework, no build step). Weather, forecasts, history and aurora data are fetched live in the browser.
- `.github/workflows/pages.yml`: runs four times an hour (plus a `workflow_dispatch` every 30 min from an outside scheduler), runs the `build_*.py` scripts, writes `data/*.json` and deploys to GitHub Pages. `data/` is not committed.
  - **Do not change the `actions/cache` `path` list.** The cache key is matched by prefix, and a changed path list starts an empty cache, wiping the Ylläs sensor log and the alert state. New state files go in `.cache/`.
- `build_station_data.py`: SLF station NEN3 snow depth (uses `server.py`'s code).
- `build_resorts.py`: lifts, runs and snow depth from each resort's own report, including per-run open/closed `status` keys that the map uses.
- `build_cams.py`: current Ylläs live-stream links.
- `snow_alert.py`: ntfy phone alert after a big snowfall (`--test` sends a test message).
- `yllas_sensor.py`: daily log of the Ylläs resort sensor.
- `build_history.py` → `history.json`: past winters for the trip estimate. Run by hand once a year.
- `build_skimap.py` → `skimap.json`, `skimap-{yllas,nendaz,verbier}.png`: pixel ski maps, cafés and fire spots from OpenStreetMap and terrain tiles. Run by hand (`pip install numpy pillow`), and commit the outputs. Downloads are cached in `.cache/skimap/`. After changing the art or the JSON, raise `?v=` where `index.html` loads them.
- `fonts/jersey10.woff2`: the body and heading font (SIL OFL, licence in `fonts/OFL.txt`). Labels use Silkscreen from Google Fonts.

## Running it

```
python server.py        # http://localhost:8765, also serves SLF data live
python build_resorts.py # fills data/resorts.json for the map and slopes panels
```

There are no automated tests. Check changes in a browser at desktop width and at 375 px (phone): no console errors, no sideways scrolling, nothing cut off. The page stores visitor settings in `localStorage` under `snowwatch.*` keys, so clear those when testing first-visit behaviour (the cat tour).

## Style

- **Look:** pixel pop (Habbo-style): thick ink outlines, hard drop shadows, bright flat colours from the CSS variables in `:root`. Fonts: `--pix` for labels, `--body` and `--fat` for everything else.
- **On-page text:** short and plain. Longer explanations belong in the footer ("Reading the numbers").
- **Honest numbers:** label modelled values as models, show how old each reading is, and never present a guess as a measurement. Keep the comparison with last season rather than adding a "normal year" band.
- **Motion:** respect `prefers-reduced-motion` (no animation, no sledging cats).
- **Accessibility:** buttons need labels, interactive parts must work by keyboard, and touch targets should be at least 36 px.
