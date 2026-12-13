# Snow Watch ❄ Ylläs & Nendaz

A pixel-pop snow dashboard comparing Ylläs (Finnish Lapland) and Nendaz (Switzerland):
live weather, measured snow depth, season snowfall against last season, an 8-day
forecast, trip dates and live webcams.

**Site:** served by GitHub Pages from `index.html`.

## Data sources
- **Forecast, snowfall and history:** [Open-Meteo](https://open-meteo.com/) (weather models + ERA5 reanalysis). Modelled, fetched live in the browser.
- **Measured snow depth, Ylläs:** the resort's own sensor (north side of the fell, 400 m), read from yllas.fi by `build_resorts.py`. The resort only publishes the current reading, so `yllas_sensor.py` keeps a daily log in `data/yllas-sensor.json`, starts it from readings in archived copies of the page (`yllas-sensor.json`), and fills gaps and past winters from [FMI](https://en.ilmatieteenlaitos.fi/open-data)'s Kolari gauge adjusted to match.
- **Measured snow depth, Nendaz village:** [MeteoSwiss open data](https://data.geo.admin.ch/), daily hand reading in Hérémence (1,218 m, 8 km east). Fetched live in the browser.
- **Measured snow depth, Nendaz slopes:** [SLF](https://www.slf.ch/) IMIS station NEN3 Combatzeline (2,203 m). SLF can't be read from a browser, so `.github/workflows/pages.yml` runs `build_station_data.py` (scheduled every 15 minutes, though GitHub often delays or skips runs) and publishes `data/slf-NEN3.json` with the site.
- **Webcams:** [Fintraffic Digitraffic](https://www.digitraffic.fi/en/road-traffic/) road-weather cameras (CC BY 4.0), Ylläs Ski Resort's YouTube live streams and slope cams, and Nendaz [Roundshot](https://nendaz.roundshot.com/) 360° cameras. `build_cams.py` refreshes the live-stream links into `data/cams.json`.
- **Resort reports (lifts/slopes open, resort snow depth, avalanche level):** Ylläs from yllas.fi and its official slope map; Nendaz from the public [Infosnow](https://www.infosnow.ch/~apgmontagne/?lang=en&pid=36&tab=web-wi) report. `build_resorts.py` collects them into `data/resorts.json`.
- **Aurora outlook:** [NOAA SWPC](https://www.swpc.noaa.gov/) Kp forecast plus Open-Meteo night-time cloud cover, fetched in the browser.
- **Trip outlook:** ECMWF long-range (46-day) ensemble via Open-Meteo's seasonal API, compared with the last 10 winters of ERA5.

## Trip dates
Currently the same for every visitor: `SHARED_TRIPS` in `index.html`. Set it to `null` to let each visitor
pick their own dates in the page (✈ Trip dates), saved in their browser. In that mode,
“Copy share link” makes a link such as `?trip=nendaz:2030-03-01:2030-03-08:Ski%20week` that sets them for whoever opens it.

## Run locally
```
python server.py
```
then open http://localhost:8765 (serves the page and the SLF data live).

`build_snapshot.py` builds a self-contained snapshot (data + webcam stills) for hosts that block outside requests.

## Trip estimate ("When you get there")

`history.json` holds past winters' daily measured depth at the stations. The page combines it with
today's reading and the 7-day snowfall forecast to estimate the depth on the trip dates.
Past winters don't change, so refresh it by hand once a year, after April (first copy the season's readings from the live `data/yllas-sensor.json` into `yllas-sensor.json`): `python build_history.py`.

## Ski maps

`skimap.json` and `skimap-*.png` are drawn by `build_skimap.py` from OpenStreetMap (© OpenStreetMap contributors, ODbL) and Terrain Tiles on AWS. There are three maps: Ylläs, Nendaz and Verbier; the last two overlap and share one live report and one day plan. Cafés, places to eat, bars and fires come from OpenStreetMap too, and `find_stops` decides which ones are close enough to a run to show. Run it by hand when a resort adds or renames a run or lift (`pip install numpy pillow`, then `python build_resorts.py && python build_skimap.py`) and commit the result; it lists anything it couldn't tie to the live report. Open and closed come from `status` in `data/resorts.json`, refreshed on every build.

The map opens from the Ski map button in the header and loads only then. When the art or `skimap.json` changes, raise the `?v=` number in `index.html` so browsers fetch the new files. A planned day is saved in the visitor's browser only.

## Big snowfall alert

`snow_alert.py` runs with every refresh and sends a phone message through [ntfy](https://ntfy.sh) when the measured depth rises 20 cm in 24 hours on the Nendaz slopes, or 10 cm at Ylläs. Between 22:00 and 07:00 UTC it waits for the morning. The channel name is the `NTFY_TOPIC` repository secret; keep it out of the code. To stop the messages, delete that secret.

## Tour

The `TOUR` list in `index.html` holds the steps the sledge cat walks visitors through: what to light up (`on`), and which panel to open first (`in`). It offers itself once per browser, and the Tour button starts it again.
