"""Draw the pixel ski maps: skimap-yllas.png, skimap-nendaz.png, skimap-verbier.png and skimap.json (runs, lifts, places, stops).

Run by hand when the resorts build something new; the results are committed.
Needs: pip install numpy pillow

Runs, lifts, cafés, huts, fire pits, forest, lakes and buildings: OpenStreetMap (ODbL), through the Overpass API.
Terrain: Terrain Tiles on AWS (Mapzen/Tilezen, from public elevation surveys).
Downloads are kept in .cache/skimap; delete that folder to fetch them again.
"""
import io, json, math, re, time, urllib.parse, urllib.request
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from build_resorts import get, key

CACHE = Path(".cache/skimap")
UA = {"User-Agent": "snow-watch/1.0"}
W = 480
MAPS = {
    # bbox s,w,n,e · centre · metres per pixel · bearing that points up · tilt · height exaggeration · y of the centre at height h0
    "yllas": dict(bbox=(67.525, 24.11, 67.615, 24.35), c=(67.5640, 24.2235), mpp=10.1, up=42, tilt=.74, k=1.75, cy=206, h0=420, H=372),
    "nendaz": dict(bbox=(46.065, 7.21, 46.215, 7.43), c=(46.1405, 7.3270), mpp=25.2, up=180, tilt=.62, k=.95, cy=232, h0=1900, H=420),
    # the other half of the 4 Vallées: its runs face away from Nendaz, so it is drawn from the Verbier side
    "verbier": dict(bbox=(46.065, 7.16, 46.155, 7.35), c=(46.1030, 7.2610), mpp=23.5, up=18, tilt=.82, k=.72, cy=205, h0=1900, H=388, live="nendaz"),
}
LEVEL = {"novice": 0, "easy": 1, "intermediate": 2, "advanced": 3, "extreme": 3, "expert": 3, "freeride": 4}
LIFT = {"gondola": "gondola", "cable_car": "cable car", "chair_lift": "chairlift", "t-bar": "T-bar", "platter": "button lift",
        "drag_lift": "drag lift", "mixed_lift": "chair and gondola", "magic_carpet": "magic carpet", "rope_tow": "rope tow", "funicular": "funicular"}

# map name -> key in the live report (data/resorts.json), for the ones that don't match by number
IY, YS = "lift/iy/", "lift/ys/"
LIFTS = {
    "yllas": {"Ylläs 1 Gondoli": IY+"yllas-1-gondoli", "Ylläs Express": IY+"yllas-express", "Vekkuli": IY+"vekkuli", "Saaga": IY+"saaga", "Länsiraja": IY+"lansiraja",
              "Sportti": IY+"sportti", "Huippu": IY+"huippu", "Aurinko": IY+"aurinko", "Taikamatto": IY+"yllas-kids-south/taikamatto", "Perhe E": IY+"perhe", "Perhe W": YS+"perhe",
              "Tenava": YS+"tenava", "Ylläs 1": YS+"yllas-1-ja-2", "Ylläs 2": YS+"yllas-1-ja-2", "Jokeri 1": YS+"jokeri-1-ja-2", "Jokeri 2": YS+"jokeri-1-ja-2", "Kuru": YS+"kuru",
              "Jokeri-Pokeri": YS+"jokeri-pokeri", "Kulkuri": YS+"kulkuri", "Matto": YS+"yllas-kids-north", "Ankkuri": YS+"ankkuri", "Ankkurinappi": YS+"ankkurinappi",
              "Aurinkosompa": YS+"aurinkosompa", "Ylläs Aurinko Express": YS+"yllas-aurinko-express", "Dondo": YS+"dondo"},
    "nendaz": {"Tracouet": "nendaz/tracouet", "Prarion": "nendaz/prarion-tracouet", "Prarion-Plan-du-Fou": "nendaz/prarion-plan-du-fou", "Siviez": "nendaz/siviez-plan-du-fou",
               "Combatseline": "nendaz/combatseline", "Greppon Blanc 1": "nendaz/greppon-blanc-1", "Greppon Blanc 2": "nendaz/greppon-blanc-2", "Tortin": "nendaz/tortin",
               "Alpage": "nendaz/alpage", "La Dent": "nendaz/la-dent", "Jean-Pierre": "nendaz/jean-pierre", "The Siviez Magic Carpet": "nendaz/tapis-de-siviez",
               "Tortin-Chassoure": "verbier/tortin-chassoure", "Tortin - Col des Gentianes": "mont-fort/tortin-col-des-gentianes-mont-fort-1", "Attelas": "verbier/attelas",
               "Funispace": "verbier/funispace", "Lac des Vaux 1": "verbier/lac-des-vaux-1", "Lac des Vaux 2": "verbier/lac-des-vaux-2", "Mont-Gelé": "verbier/mont-gele",
               "Les Masses": "thyon/les-masses", "Trabanta": "thyon/trabanta", "La Matze": "thyon/la-matze", "Joc": "thyon/joc", "Petit Vallon": "thyon/petit-vallon",
               "Piccolo": "thyon/piccolo", "Theytaz 2": "thyon/theytaz-2", "Muraz": "thyon/muraz", "Ethérolla": "thyon/etherolla", "Slow Vallon": "thyon/slow-vallon",
               "Veysonnaz": "veysonnaz/veysonnaz", "Piste de l'Ours": "veysonnaz/piste-de-l-ours", "Bambino 1": "veysonnaz/bambino-i", "Bambino 2": "veysonnaz/bambino-ii",
               "Inalpe": "veysonnaz/inalpe", "Drus": "veysonnaz/drus", "Cheminée": "veysonnaz/cheminee", "Tsa": "veysonnaz/tsa",
               "TSD6 - Les Chottes - La Meina - Greppon Blanc (en projet)": "veysonnaz/les-chottes-la-meina-greppon-blanc"},
}
LIFTS["verbier"] = {**LIFTS["nendaz"], "Jumbo": "mont-fort/la-chaux-col-des-gentianes-jumbo", "Mont-Fort": "mont-fort/col-des-gentianes-mont-fort-mont-fort-2", "Gentianes": "mont-fort/gentianes",
                    "Châble - Verbier": "verbier/le-chable-verbier", "Médran 4": "verbier/barnes-line-medran-4", "Médran 2": "verbier/medran-2", "Mayentzet": "verbier/mayentzet",
                    "Chaux Express": "verbier/chaux-express", "Chaux-Express": "verbier/chaux-express", "Chaux 2": "verbier/chaux-2", "Esserts": "verbier/esserts", "Moulins": "verbier/moulins",
                    "Rouge": "verbier/rouge", "TMX Savoleyres": "savoleyres/piguet-galland-tmx-savoleyres", "Tzoumaz": "savoleyres/la-tzoumaz-savoleyres", "Les Etablons": "savoleyres/etablons",
                    "Taillay": "savoleyres/taillay", "Nord": "savoleyres/nord", "Tournelle": "savoleyres/tournelle"}
RUNS = {
    "Mont-Fort": "mont-fort/mont-fort", "Gentianes - La Chaux": "mont-fort/cabane", "Gentianes": "mont-fort/gentianes-teleski", "La Chaux": "verbier/chaux", "Lac": "verbier/lacs", "Combe": "verbier/combe",
    "Fontanet": "verbier/fontanet", "Hattey": "verbier/hattey", "Grands Creux": "verbier/grands-creux", "Bleue à Fernand": "verbier/bleue-a-fernand", "Les Esserts": "verbier/esserts", "Le Rouge": "verbier/rouge",
    "Les Moulins": "verbier/moulins", "Clambin": "verbier/clambin", "Route des Ruinettes": "verbier/route-de-medran", "FIS": ("verbier/fis-superieure", "verbier/fis-intermediaire", "verbier/fis-inferieure"),
    "Cœur supérieur": "savoleyres/cur-superieur", "Cœur inférieur": "savoleyres/cur-inferieur", "Combe du Nord": "savoleyres/combe-du-nord", "Croix de Cœur - Planards": "savoleyres/croix-de-coeur-planards",
    "Planards - Carrefour": "savoleyres/planards-carrefour",
    "Alpage": "nendaz/l-alpage", "Bambino": "veysonnaz/bambino", "Chassoure - Tortin": "verbier/chassoure-tortin", "Cheminée": "veysonnaz/cheminee", "Col des Mines": "verbier/col-des-mines",
    "Combatseline": "nendaz/combatseline", "Etiértses": "verbier/etiertses", "Gentianes - Tortin": "mont-fort/gentianes-tortin", "Greppon Blanc 1 & 2, lower": "nendaz/greppon-blanc-1-2-partie-inferieure",
    "Greppon Blanc 1 & 2, upper": "nendaz/greppon-blanc-1-2-partie-superieure", "Greppon Blanc 3": "nendaz/greppon-blanc-3", "Grande Journée": "verbier/mont-gele-tortin-grande-journee",
    "Jean-Pierre": ("nendaz/grande-jean-pierre", "nendaz/petite-jean-pierre"), "L'Eteygeon": "nendaz/l-eteygeon", "L'Etherolla": "thyon/etherolla", "La Dent": "nendaz/la-dent", "La Joc": "thyon/joc",
    "La Meina": "nendaz/la-meina", "La Nationale": "nendaz/la-nationale", "Les Chottes": "veysonnaz/les-chottes", "Les Crêtes": "thyon/les-cretes", "Les Drus": "veysonnaz/les-drus",
    "Les Masses": "thyon/les-masses", "Les Mayens": "veysonnaz/les-mayens", "Les Profs": "verbier/piste-des-profs", "Mt-Gelé - La Chaux": "verbier/mont-gele-chaux", "Muraz": "thyon/muraz",
    "Novelly": "nendaz/novelly", "Petit Vallon": "thyon/petit-vallon", "Piccolo": "thyon/piccolo", "Piste de l'Ours": "veysonnaz/piste-de-l-ours", "Plan du Fou - Siviez": "nendaz/plan-du-fou-siviez",
    "Theytaz 2": "thyon/theytaz-2", "Tortin - Siviez": "nendaz/tortin-siviez", "Trabanta": "thyon/trabanta", "Tracouet - Prarion": "nendaz/tracouet-prarion", "Tsa": "veysonnaz/tsa",
    "Vallon d'Arbi": "verbier/vallon-d-arbi", "Variante Pracondu": "nendaz/variante-pracondu", "Attelas": "verbier/attelas",
}
SAME = {"Piste de Clambin": "Clambin", "Croix de coeur - Planards": "Croix de Cœur - Planards", "Planards-Carrefour": "Planards - Carrefour",
        "Châssoure - Tortin": "Chassoure - Tortin", "Chassoure-Tortin": "Chassoure - Tortin", "Gentianes-Tortin": "Gentianes - Tortin", "Crêtes": "Les Crêtes",
        "Greppon Blanc 1&2 inf.": "Greppon Blanc 1 & 2, lower", "Greppon Blanc 1&2 sup.": "Greppon Blanc 1 & 2, upper", "La Grande Journée (Mt-Gelé - Tortin)": "Grande Journée",
        "Vallon d'Arbi/Col des Mines": "Vallon d'Arbi", "Vallon d'Arbi/Col des Mines (sometimes, rarely groomed, only this upper part)": "Vallon d'Arbi"}
PLACES = {   # name, lat, lon, height (None = read from the terrain), kind
    "yllas": [("Ylläs", 67.5676, 24.2200, 718, "peak"), ("Äkäslompolo side", 67.5806, 24.2035, None, "village"), ("Ylläsjärvi side", 67.5515, 24.2530, None, "village")],
    "nendaz": [("Haute-Nendaz", 46.1822, 7.2945, None, "village"), ("Siviez", 46.1349, 7.3165, None, "village"), ("Veysonnaz", 46.1957, 7.3405, None, "village"),
               ("Thyon", 46.1805, 7.3730, None, "village"), ("Tracouet", 46.1612, 7.2835, 2200, "peak"), ("Plan du Fou", 46.1400, 7.2943, 2430, "peak"),
               ("Dent de Nendaz", 46.1545, 7.2905, 2463, "peak"), ("Tortin", 46.1130, 7.3045, 2045, "village"), ("Greppon Blanc", 46.1445, 7.3560, 2700, "peak"),
               ("Chassoure", 46.1041, 7.2790, 2740, "peak"), ("Mont Gelé", 46.0960, 7.2795, 3023, "peak")],
    "verbier": [("Verbier", 46.0965, 7.2290, None, "village"), ("Mont Fort", 46.0828, 7.3185, 3328, "peak"), ("Attelas", 46.0990, 7.2690, 2727, "peak"), ("Savoleyres", 46.1222, 7.2189, 2354, "peak"),
                ("Mont Gelé", 46.0960, 7.2795, 3023, "peak"), ("Chassoure", 46.1041, 7.2790, 2740, "peak"), ("Tortin", 46.1130, 7.3045, 2045, "village"), ("La Tzoumaz", 46.1446, 7.2345, None, "village"),
                ("Les Ruinettes", 46.0912, 7.2525, None, "village")],
}
FOOD = {"pizza": "pizza", "burger": "burgers", "regional": "local food", "italian": "Italian", "thai": "Thai", "french": "French"}


def find_stops(els, near, name):
    """Cafés, places to eat, bars and fires: {n, t, what, at}. `near` gives metres to the closest run or lift."""
    out = []
    for e in els:
        t, nm = e["tags"], e["tags"].get("name", "").strip()
        g = [(p["lat"], p["lon"]) for p in e["geometry"]] if e["type"] == "way" else [(e["lat"], e["lon"])] if e["type"] == "node" else [(e["bounds"]["minlat"], e["bounds"]["minlon"])]
        at = tuple(sum(c) / len(g) for c in zip(*g))
        am, cu = t.get("amenity"), re.split(r"[;,]", t.get("cuisine", ""))
        if t.get("access") in ("private", "no") or (t.get("access") == "customers" and not nm):
            continue
        if am in ("cafe", "restaurant", "fast_food", "bar", "pub", "biergarten") or (t.get("tourism") == "alpine_hut" and nm):
            kind = "cafe" if am == "cafe" or "cafe" in cu or name == "yllas" and "kuppila" in nm.lower() else "bar" if am in ("bar", "pub", "biergarten") else "food"
        elif t.get("fireplace") == "yes" or t.get("leisure") == "firepit" or am == "bbq" or re.search(r"(kota|laavu)$", nm):
            kind = "fire"
        else:
            continue
        d = near(at)
        if (not nm and kind != "fire") or d > (2500 if kind == "fire" and name == "yllas" else 400 if kind == "fire" else 200):
            continue
        hut = bool(re.search(r"kota|tupa", nm)) or t.get("tourism") == "wilderness_hut"
        what = ("hut with a fire" if hut else "shelter with a fire" if t.get("shelter_type") or "laavu" in nm else "fire pit" if name == "yllas" else "grill spot") if kind == "fire" else \
            "mountain hut" if t.get("tourism") == "alpine_hut" else ", ".join(dict.fromkeys(FOOD[c] for c in cu if c in FOOD))
        out.append(dict(n=nm or what.capitalize(), t=kind, what=what, at=at, d=round(d), named=bool(nm)))
    # the same place is often mapped twice: as a building and as a business, or as a hut and its fire
    keep = []
    for x in sorted(out, key=lambda x: (not x["named"], not x["what"])):
        far = lambda y: math.hypot((x["at"][0] - y["at"][0]) * 111320, (x["at"][1] - y["at"][1]) * 111320 * math.cos(math.radians(x["at"][0])))
        if not any(far(y) < 120 and (x["n"].lower().startswith(y["n"].lower()) or y["n"].lower().startswith(x["n"].lower()) or x["t"] == y["t"] == "fire") for y in keep):
            keep.append(x)
    return keep


def fetch(url, data=None):
    return urllib.request.urlopen(urllib.request.Request(url, data=data, headers=UA), timeout=180).read()


def slim(j):
    """Forests and lakes come with far more detail than a map pixel shows; keeping all of it needs over 1 GB."""
    def thin(g):
        out = [g[0]]
        for p in g[1:-1]:
            if abs(p["lat"] - out[-1]["lat"]) + abs(p["lon"] - out[-1]["lon"]) > .00022:
                out.append(p)
        return out + g[-1:]
    for e in j["elements"]:
        if "building" in e.get("tags", {}) and e.get("geometry"):   # only a dot on the map
            e["geometry"], e["tags"] = e["geometry"][:1], {"building": "yes"}
        elif e.get("geometry"):
            e["geometry"] = thin(e["geometry"])
        for m in e.get("members", []):
            if m.get("geometry"):
                m["geometry"] = thin(m["geometry"])
        e.pop("nodes", None)
    return j


def overpass(path, body):
    if path.exists():
        return json.loads(path.read_bytes())
    for t in range(8):
        host = ("https://overpass.private.coffee", "https://overpass-api.de")[t % 2]
        try:
            j = json.loads(fetch(host + "/api/interpreter", urllib.parse.urlencode({"data": f"[out:json][timeout:170];({body});out geom;"}).encode()))
            if path.stem.endswith("_land"):
                slim(j)
            path.write_text(json.dumps(j))
            return j
        except Exception as e:
            print(host, e)
            time.sleep(10)
    raise SystemExit("OpenStreetMap download failed; try again later")


def dense_ll(g, gap=.0002):   # a lift is mapped by its two ends, so fill in the line between
    for a, c in zip(g, g[1:]):
        n = max(1, int((abs(a["lat"] - c["lat"]) + abs(a["lon"] - c["lon"])) / gap))
        for i in range(n):
            yield {"lat": a["lat"] + (c["lat"] - a["lat"]) * i / n, "lon": a["lon"] + (c["lon"] - a["lon"]) * i / n}


def tile_xy(lat, lon, z):
    n = 2 ** z
    return (lon + 180) / 360 * n, (1 - np.arcsinh(np.tan(np.radians(lat))) / np.pi) / 2 * n


def terrain(path, bbox, z=13):
    if not path.exists():
        s, w, n, e = bbox
        x0, y0 = (int(v) for v in tile_xy(n, w, z))
        x1, y1 = (int(v) for v in tile_xy(s, e, z))
        A = np.zeros(((y1 - y0 + 1) * 256, (x1 - x0 + 1) * 256), np.float32)
        for x in range(x0, x1 + 1):
            for y in range(y0, y1 + 1):
                a = np.asarray(Image.open(io.BytesIO(fetch(f"https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"))).convert("RGB")).astype(np.float32)
                A[(y - y0) * 256:(y - y0 + 1) * 256, (x - x0) * 256:(x - x0 + 1) * 256] = a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768
        np.savez_compressed(path, a=A, x0=x0, y0=y0, z=z)
    return np.load(path)


def official_lengths():
    """Ylläs's own slope numbers -> (length, drop) in metres and the run's name, from the same file as the live status."""
    out, names = {}, {}
    for side, pre in (("isoyllas", "iy"), ("yllasski", "ys")):
        v = dict(re.findall(r"var\s+(\w+)\s*=\s*'([^']*)'", get(f"https://www.panoraama.com/yllas/huolto/{side}_scripti.php?vmu=8")))
        for k, x in v.items():
            if re.fullmatch(pre + r"_\d+_nimi", k) and (v.get(k[:-5] + "_pituus") or pre == "ys"):
                names.setdefault(v.get(k[:-5], ""), re.sub(r"\s*(\(|/).*", "", x).strip().replace("Jokeririnne1", "Jokeririnne 1"))
            m = re.fullmatch(r"(\d+)/(\d+)m", x.strip())
            if m and re.fullmatch(pre + r"_\d+_pituus", k):
                out.setdefault(v.get(k[:-7], ""), (int(m[1]), int(m[2])))
    return out, names


def build(name, M):
    H = M["H"]
    b = ",".join(map(str, M["bbox"]))
    ski = overpass(CACHE / f"{name}.json", f'way["piste:type"="downhill"]({b});relation["piste:type"="downhill"]({b});way["aerialway"]({b});way["railway"="funicular"]({b});')["elements"]
    land = overpass(CACHE / f"{name}_land.json", f'way["natural"~"wood|water|glacier"]({b});way["landuse"="forest"]({b});relation["natural"~"wood|water|glacier"]({b});relation["landuse"="forest"]({b});way["building"]({b});')["elements"]
    stops = overpass(CACHE / f"{name}_stops.json", "".join(f"nwr{f}({b});" for f in ('["amenity"~"^(restaurant|cafe|bar|pub|fast_food|biergarten|bbq)$"]', '["leisure"="firepit"]',
                     '["tourism"~"^(alpine_hut|wilderness_hut|picnic_site)$"]', '["amenity"="shelter"]', '["fireplace"="yes"]')))["elements"]
    T = terrain(CACHE / f"{name}_dem.npz", M["bbox"])
    dem, tx0, ty0, z = T["a"], int(T["x0"]), int(T["y0"]), int(T["z"])
    lat0, lon0 = M["c"]
    mlat, mlon = 111320., 111320. * math.cos(math.radians(lat0))
    up = math.radians(M["up"])

    def to_uv(lat, lon):
        e, n = (np.asarray(lon) - lon0) * mlon, (np.asarray(lat) - lat0) * mlat
        return e * math.cos(up) - n * math.sin(up), e * math.sin(up) + n * math.cos(up)

    def to_ll(u, v):
        e, n = u * math.cos(up) + v * math.sin(up), -u * math.sin(up) + v * math.cos(up)
        return lat0 + n / mlat, lon0 + e / mlon

    def dem_px(lat, lon):
        x, y = tile_xy(np.asarray(lat), np.asarray(lon), z)
        return np.clip((x - tx0) * 256, 0, dem.shape[1] - 2), np.clip((y - ty0) * 256, 0, dem.shape[0] - 2)

    def height(lat, lon):
        x, y = dem_px(lat, lon)
        xi, yi = x.astype(int), y.astype(int)
        fx, fy = x - xi, y - yi
        return (dem[yi, xi] * (1 - fx) + dem[yi, xi + 1] * fx) * (1 - fy) + (dem[yi + 1, xi] * (1 - fx) + dem[yi + 1, xi + 1] * fx) * fy

    mpp, tilt, k = M["mpp"], M["tilt"], M["k"]

    def screen(u, v, h):
        return u / mpp + W / 2, M["cy"] - v * tilt / mpp - (h - M["h0"]) * k / mpp

    # masks on the terrain grid: forest, water, glacier
    def mask(want):
        im = Image.new("1", (dem.shape[1], dem.shape[0]))
        d = ImageDraw.Draw(im)
        rings = []
        for e in land:
            t = e.get("tags", {})
            if not want(t):
                continue
            ways = [e.get("geometry")] if e["type"] == "way" else None
            if ways:
                rings.append((1, ways[0]))
            else:   # stitch the member ways of a multipolygon into rings
                for role, fill in (("outer", 1), ("inner", 0)):
                    segs = [m["geometry"][:] for m in e.get("members", []) if m.get("role") == role and m.get("geometry")]
                    while segs:
                        r = segs.pop(0)
                        grew = True
                        while grew and r[0] != r[-1]:
                            grew = False
                            for i, s in enumerate(segs):
                                if s[0] == r[-1]: r += s[1:]
                                elif s[-1] == r[-1]: r += s[::-1][1:]
                                else: continue
                                segs.pop(i); grew = True
                                break
                        rings.append((fill, r))
        for fill, r in sorted(rings, key=lambda x: -x[0]):
            x, y = dem_px([p["lat"] for p in r], [p["lon"] for p in r])
            if len(r) > 2:
                d.polygon(list(zip(x.tolist(), y.tolist())), fill=fill)
        return np.asarray(im)

    forest = mask(lambda t: t.get("natural") == "wood" or t.get("landuse") == "forest")
    water = mask(lambda t: t.get("natural") == "water")
    ice = mask(lambda t: t.get("natural") == "glacier")

    # terrain, one screen column at a time from near to far, hiding what is behind a ridge
    step = mpp * .45
    vs = np.arange(-H * mpp / tilt, H * mpp / tilt * 1.3, step)
    us = (np.arange(W) + .5 - W / 2) * mpp
    U, V = np.meshgrid(us, vs)
    la, lo = to_ll(U, V)
    dx, dy = dem_px(la, lo)
    inside = (dx > 0) & (dx < dem.shape[1] - 2) & (dy > 0) & (dy < dem.shape[0] - 2)
    Z = height(la, lo)
    gu, gv = np.gradient(Z, mpp, axis=1), np.gradient(Z, step, axis=0)
    ky = 2.6 if name == "yllas" else .95
    nrm = np.sqrt(1 + (gu * ky) ** 2 + (gv * ky) ** 2)
    lit = (.62 * gu * ky * 1 - .25 * gv * ky + .62) / nrm      # light from the upper left
    lit = np.clip((lit - .62) * 1.15 + .62, 0, 1)
    SY = screen(U, V, Z)[1]
    xi, yi = dx.astype(int), dy.astype(int)
    F, Q, G = forest[yi, xi], water[yi, xi], ice[yi, xi]
    bayer = np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]) / 16 - .47
    SNOW = np.array([[158, 170, 219], [180, 193, 231], [202, 213, 241], [222, 231, 249], [240, 245, 255], [255, 255, 255]])
    WOOD = np.array([[112, 154, 160], [124, 167, 168], [138, 180, 177], [154, 193, 187], [172, 206, 199], [190, 218, 210]])
    img = np.zeros((H, W, 4), np.uint8)
    depth = np.full((H, W), 1e9)
    for x in range(W):
        yb = H
        for j in range(len(vs)):
            if not inside[j, x]:
                continue
            y = int(math.floor(SY[j, x]))
            if y >= yb:
                continue
            for yy in range(max(y, 0), yb):
                lv = int(np.clip(lit[j, x] * 6.4 - .55 + bayer[yy % 4, x % 4] * .6, 0, 5))
                c = (WOOD if F[j, x] else SNOW)[lv]
                if Q[j, x]:
                    c = (178, 214, 240) if (x + yy * 2) % 7 else (214, 236, 252)
                img[yy, x, :3], img[yy, x, 3] = c, 255
                depth[yy, x] = vs[j]
            yb = max(y, 0)
            if yb == 0:
                break

    def visible(x, y, v, slack=120):
        x, y = int(x), int(y)
        return 0 <= x < W and 0 <= y < H and v - depth[y, x] < slack

    # runs: join the pieces of each run, top to bottom
    groups = defaultdict(list)
    for e in ski:
        t = e.get("tags", {})
        if t.get("piste:type") != "downhill" or e["type"] != "way" or t.get("area") == "yes":
            continue
        g = [(p["lat"], p["lon"]) for p in e["geometry"]]
        if len(g) > 3 and g[0] == g[-1]:
            continue
        nm = (t.get("piste:name") or t.get("name") or "").strip()
        nm = re.sub(r"\s*siirtymä$", "", SAME.get(nm, nm))
        ref = (t.get("piste:ref") or t.get("ref") or "").strip() if name == "yllas" else ""
        for one in (ref.split(",") if ref else [""]):
            groups[(one.strip(), nm if not one else "", "" if ref or nm else e["id"])].append((g, nm, LEVEL.get(t.get("piste:difficulty"), None)))

    def project(g):
        lat, lon = np.array(g).T
        u, v = to_uv(lat, lon)
        h = height(lat, lon)
        x, y = screen(u, v, h)
        return u, v, h, x, y

    def dense(g, gap=8):
        out = [g[0]]
        for a, c in zip(g, g[1:]):
            d = math.hypot((c[0] - a[0]) * mlat, (c[1] - a[1]) * mlon)
            n = max(1, int(d / gap / (mpp / 10)))
            out += [(a[0] + (c[0] - a[0]) * i / n, a[1] + (c[1] - a[1]) * i / n) for i in range(1, n + 1)]
        return out

    def pixels(g):
        _, _, _, x, y = project(dense(g))
        out = []
        for p in zip(np.floor(x).astype(int).tolist(), np.floor(y).astype(int).tolist()):
            if not out or out[-1] != p:
                out.append(p)
        return out

    def inframe(px):
        return sum(0 <= a < W and 4 <= c < H for a, c in px) / len(px) > .9

    metres = lambda a, c: math.hypot((a[0] - c[0]) * mlat, (a[1] - c[1]) * mlon)
    hgt = lambda p: float(height([p[0]], [p[1]])[0])
    length = lambda g: sum(math.hypot(metres(a, c), hgt(a) - hgt(c)) for a, c in zip(g, g[1:]))
    runs, near_piste = [], np.zeros((H, W), bool)
    live = json.loads(Path("data/resorts.json").read_text(encoding="utf-8"))[M.get("live", name)]["status"]
    missing = []
    official, titles = official_lengths() if name == "yllas" else ({}, {})
    # long runs share their lower part with others; the map lists the pieces of those in order
    ways = {e["id"]: [(p["lat"], p["lon"]) for p in e["geometry"]] for e in ski if e["type"] == "way" and e.get("tags", {}).get("piste:type") == "downhill" and e["tags"].get("area") != "yes"}
    routes = {e["tags"]["ref"]: [ways[m["ref"]] for m in e["members"] if m["ref"] in ways] for e in ski if e["type"] == "relation" and e["tags"].get("ref") and name == "yllas"}
    for e in ski:   # renumbered since it was mapped: the old 9 "Tekniikkarinne 1" is 27 now
        if e["type"] == "relation" and e["tags"].get("name") == "Tekniikkarinne 1":
            routes.pop("9", None)
            routes["27"] = [ways[m["ref"]] for m in e["members"]]
            groups[("27", "", "")] = [(g, "", 1) for g in routes["27"]]
    for (ref, _, _), parts in groups.items():
        segs = [g if hgt(g[0]) >= hgt(g[-1]) else g[::-1] for g, _, _ in parts]
        # a piece can cross another one half way down, so follow the longest way on from each end
        left = sorted((g if hgt(g[0]) >= hgt(g[-1]) else g[::-1] for g in routes.get(ref, segs)), key=lambda g: -hgt(g[0]))
        path = left.pop(0)[:]
        while True:
            nxt = [(i, j, g) for i, g in enumerate(left) for j in range(len(g) - 1) if metres(g[j], path[-1]) < 45]
            if not nxt:
                break
            i, j, g = max(nxt, key=lambda x: length(x[2][x[1]:]))
            path += g[j:]
            left = [g for n, g in enumerate(left) if n != i]
        want = official.get(ref)
        while want and length(path) < want[0] * .85:   # carry on down the run it joins, to the official length
            nxt = [g[j:] for w in ways.values() for g in [w if hgt(w[0]) >= hgt(w[-1]) else w[::-1]] for j in range(len(g) - 1)
                   if metres(g[j], path[-1]) < 45 and hgt(g[-1]) < hgt(path[-1]) - 8 and min(metres(g[-1], q) for q in path) > 45]
            if not nxt:
                break
            path += min(nxt, key=lambda g: abs(length(path) + length(g) - want[0]))
        names = [n for _, n, _ in parts if n]
        nm = max(set(names), key=names.count) if names else ""
        nm = titles.get(ref) or nm
        lv = [l for _, _, l in parts if l is not None]
        lv = max(set(lv), key=lv.count) if lv else 1
        px = [pixels(g) for g in segs]
        px = [p for p in px if inframe(p)]
        pp = pixels(path)
        if not nm and not ref and lv >= 3:   # unnamed steep lines are ski-touring routes, not marked runs
            print("  left out: unnamed, level", lv, round(length(path)), "m")
            continue
        if not px or (not nm and not ref and length(path) < 120):
            continue
        r = {"n": nm, "l": lv, "px": px, "m": round(length(path) / 50) * 50, "top": round(hgt(path[0])), "bot": round(hgt(path[-1]))}
        if want:
            r["m"], r["bot"], r["off"] = want[0], r["top"] - want[1], 1
        if ref:
            r["ref"] = ref
            ks = ["run/31a", "run/31b"] if ref == "31" else [key("run", ref)]
        else:
            ks = RUNS.get(nm, ())
            ks = ["run/" + x for x in ((ks,) if isinstance(ks, str) else ks)]
        ks = [x for x in ks if x in live] if ref else ks
        missing += [x for x in ks if x not in live]
        if ks:
            r["k"] = ks
        if inframe(pp) and len(pp) > 8 and nm + ref:
            r["path"] = pp
        if want:
            print(f"  {ref} {nm}: drawn {length(path):.0f} m, official {want[0]} m / {want[1]} m, {hgt(path[0]):.0f}-{hgt(path[-1]):.0f}")
        runs.append(r)
        for p in px:
            for a, c in p:
                near_piste[max(0, c - 3):c + 3, max(0, a - 2):a + 3] = True

    lifts = []
    for e in ski:
        t = e.get("tags", {})
        kind = t.get("aerialway") or t.get("railway")
        if kind not in LIFT or e["type"] != "way":
            continue
        g = [(p["lat"], p["lon"]) for p in e["geometry"]]
        nm = t.get("name", "")
        if nm == "Perhe":
            nm += " E" if g[0][1] > 24.22 else " W"
        ks = LIFTS[name].get(nm)
        if not ks:   # not in the resort's own report: closed for good, or a tow we can't say anything about
            print("  left out:", nm or "unnamed", kind)
            continue
        ks = ks if ks.startswith("lift/") else "lift/" + ks
        if ks not in live:
            missing.append(ks)
        if hgt(g[0]) > hgt(g[-1]):
            g = g[::-1]
        ends = pixels([g[0], g[-1]]) if len(g) < 3 else None
        _, _, _, x, y = project([g[0], g[-1]])
        if not (0 <= x[0] < W and 0 <= x[1] < W and 4 <= y[0] < H and 4 <= y[1] < H):
            print("  off the map:", nm)
            continue
        nm = re.sub(r" [EW]$", "", nm) if nm.startswith("Perhe") else "Les Chottes – Greppon Blanc" if nm.startswith("TSD6") else "Siviez beginners" if nm.startswith("The Siviez") else nm
        lifts.append({"n": nm, "t": LIFT[kind], "a": [int(x[0]), int(y[0])], "b": [int(x[1]), int(y[1])], "k": [ks],
                      "m": round(length([g[0], g[-1]]) / 10) * 10, "top": round(hgt(g[-1])), "bot": round(hgt(g[0]))})
        for s in np.linspace(0, 1, 200):
            a, c = int(x[0] + (x[1] - x[0]) * s), int(y[0] + (y[1] - y[0]) * s)
            near_piste[max(0, c - 2):c + 2, max(0, a - 2):a + 2] = True

    # trees and houses, far to near
    rng = np.random.default_rng(7)
    things = []
    for v in np.arange(vs[0], vs[-1], mpp * 8):
        for u in np.arange(us[0], us[-1], mpp * 6.5):
            uu, vv = u + rng.uniform(-2, 2) * mpp, v + rng.uniform(-2, 2) * mpp
            la1, lo1 = to_ll(uu, vv)
            x, y = dem_px([la1], [lo1])
            if forest[int(y[0]), int(x[0])] and rng.random() < .3:
                h = float(height([la1], [lo1])[0])
                sx, sy = screen(uu, vv, h)
                if visible(sx, sy, vv) and not near_piste[int(sy), int(sx)]:
                    things.append((vv, int(sx), int(sy), "tree", rng.integers(0, 3)))
    cells = defaultdict(int)
    gx, gy, least = (9, 8, 2) if name == "yllas" else (20, 16, 16)
    for e in land:
        if "building" in e.get("tags", {}) and e["type"] == "way":
            p = e["geometry"][0]
            u, v = to_uv(p["lat"], p["lon"])
            h = hgt((p["lat"], p["lon"]))
            sx, sy = screen(float(u), float(v), h)
            if visible(sx, sy, float(v)):
                cells[(int(sx) // gx, int(sy) // gy)] += 1
                if cells[(int(sx) // gx, int(sy) // gy)] == least and not near_piste[int(sy), int(sx)]:
                    things.append((float(v), int(sx), int(sy), "house", (int(sx) * 7 + int(sy)) % 3))

    def dot(x, y, c):
        if 0 <= x < W and 0 <= y < H:
            img[y, x] = (*c, 255)

    for _, x, y, what, i in sorted(things, key=lambda t: -t[0]):
        if what == "tree":
            g = [(84, 140, 134), (92, 150, 140), (102, 160, 148)][i]
            for dy_, w in ((-5, 0), (-4, 0), (-3, 1), (-2, 1), (-1, 2)):
                for d in range(-w, w + 1):
                    dot(x + d, y + dy_, (196, 222, 226) if dy_ == -5 and i else g if d < 1 else tuple(int(c * .75) for c in g))
            dot(x, y, (93, 58, 34))
        else:
            wall = [(168, 95, 50), (190, 112, 62), (146, 78, 46)][i]
            for d in range(-2, 3): dot(x + d, y - 3, (255, 255, 255))
            for d in range(-1, 2): dot(x + d, y - 4, (255, 255, 255))
            for r_ in (-2, -1, 0):
                for d in range(-2, 2): dot(x + d, y + r_, wall)
            dot(x - 1, y - 1, (255, 210, 63))
            dot(x + 2, y - 2, (27, 19, 64)); dot(x + 2, y - 1, (27, 19, 64)); dot(x + 2, y, (27, 19, 64))

    places = []
    for nm, lat, lon, h, kind in PLACES[name]:
        u, v = to_uv(lat, lon)
        hh = hgt((lat, lon))
        x, y = screen(float(u), float(v), hh)
        if 0 <= x < W and 0 <= y < H:
            places.append({"n": nm, "x": int(x), "y": int(y), "h": h or round(hh / 10) * 10, "t": kind})
        else:
            print("  place off the map:", nm, x, y)
    line = np.array([(p["lat"], p["lon"]) for e in ski if e["type"] == "way" and (e["tags"].get("piste:type") or e["tags"].get("aerialway") in LIFT) for p in dense_ll(e["geometry"])])
    spots = []
    for x in find_stops(stops, lambda a: float(np.min(np.hypot((line[:, 0] - a[0]) * mlat, (line[:, 1] - a[1]) * mlon))), name):
        u, v = to_uv(*x["at"])
        hh = hgt(x["at"])
        sx, sy = screen(float(u), float(v), hh)
        if 3 <= sx < W - 3 and 6 <= sy < H - 3:
            spots.append({"n": x["n"], "t": x["t"], "w": x["what"], "x": int(sx), "y": int(sy), "h": round(hh / 10) * 10, "d": x["d"]})
    print("  stops:", "; ".join(f'{x["t"]} {x["n"]} {x["h"]}m' + (f' +{x["d"]}' if x["d"] > 150 else "") for x in spots))
    Image.fromarray(img).quantize(64, method=Image.Quantize.FASTOCTREE).save(f"skimap-{name}.png", optimize=True)
    print(name, len(runs), "runs,", sum("k" in r for r in runs), "with status,", len(lifts), "lifts; no such key:", missing)
    print("  no status:", sorted({r["n"] + r.get("ref", "") for r in runs if "k" not in r}))
    return {"w": W, "h": H, "runs": runs, "lifts": lifts, "places": places, "stops": spots}


if __name__ == "__main__":
    CACHE.mkdir(parents=True, exist_ok=True)
    out = {k: build(k, M) for k, M in MAPS.items()}

    def flat(px):   # [[x,y],…] -> [x,y,dx,dy,…]: steps are small, so the file stays small
        a = [*px[0]]
        for p, q in zip(px, px[1:]):
            a += [q[0] - p[0], q[1] - p[1]]
        return a
    for m in out.values():
        for r in m["runs"]:
            r["px"] = [flat(p) for p in r["px"]]
            if "path" in r:
                r["path"] = flat(r["path"])
    Path("skimap.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print({p.name: p.stat().st_size for p in Path(".").glob("skimap*")})
