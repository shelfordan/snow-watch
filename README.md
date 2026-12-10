# Snow Watch ❄ Ylläs vs Nendaz

A pixel-pop snow dashboard comparing Ylläs (Finnish Lapland) and Nendaz (Switzerland):
live weather, measured snow depth, season snowfall against last season, an 8-day
forecast, your own trip dates and live webcams.

**Site:** served by GitHub Pages from `index.html`.

## Data sources
- **Forecast, snowfall and history:** [Open-Meteo](https://open-meteo.com/) (weather models + ERA5 reanalysis). Modelled, fetched live in the browser.
- **Measured snow depth, Ylläs:** [FMI open data](https://en.ilmatieteenlaitos.fi/open-data), station Kolari Kattilamaa. Fetched live in the browser.
- **Measured snow depth, Nendaz:** [SLF](https://www.slf.ch/) IMIS station NEN3 Combatzeline (2,203 m). SLF can't be read from a browser, so `.github/workflows/pages.yml` runs `build_station_data.py` hourly and publishes `data/slf-NEN3.json` with the site.
- **Webcams:** [Fintraffic Digitraffic](https://www.digitraffic.fi/en/road-traffic/) road-weather cameras (CC BY 4.0) and the Nendaz [Roundshot](https://nendaz.roundshot.com/) 360° camera.

## Trip dates
Not stored in the code. Set them in the page (✈ Trip dates); they're saved in your browser.
“Copy share link” makes a link such as `?trip=nendaz:2027-01-23:2027-01-30:Ski%20week` that sets them for whoever opens it.

## Run locally
```
python server.py
```
then open http://localhost:8765 (serves the page and the SLF data live).

`build_snapshot.py` builds a self-contained snapshot (data + webcam stills) for hosts that block outside requests.
