"""
Echte Videos als Reel-Hintergrund (Schritt C, Wunsch Attila 24.11.2026).

Quelle: Pixabay oder Pexels (beide frei auch fuer kommerzielle Nutzung, ohne Namensnennung; nur Motive OHNE erkennbare
Menschen: Mond, Sternenhimmel, Kerzen, Meer, Feuer, Wald, Wolken). Der API-Schluessel steht nur in Railway:
  PIXABAY_API_KEY  -- Pixabay (Pexels gibt seit Nov. 2026 keine neuen Schluessel aus)
  PEXELS_API_KEY   -- Pexels (falls vorhanden); ohne beide Schluessel bleibt alles wie bisher (gezeichnete Szenen)
  STOCK_ANTEIL     -- Anteil der Reels mit echtem Video (Standard 1 = alle, seit 13.12.), 0 = aus
Die Videos werden in STOCK_DIR (Standard /tmp/soraya-stock) zwischengespeichert.
"""
from __future__ import annotations

import os

import requests

API = "https://api.pexels.com/videos/search"
PIXABAY_API = "https://pixabay.com/api/videos/"

# Suchbegriffe je Jahreszeit und Farbwelt (reel.welt) -- bewusst ohne Menschen (Wunsch Attila 13.12.: Videos passend
# zur Jahreszeit). Winter = Dez-Feb, Fruehling = Maer-Mai, Sommer = Jun-Aug, Herbst = Sep-Nov (Nordhalbkugel, Ungarn).
SAISON_SUCHEN = {
    "winter": {
        "mitternacht": ["full moon winter night", "snowy night moon"],
        "wasser": ["frozen lake winter", "snowfall over water"],
        "feuer": ["fireplace flames dark", "candle flame winter window"],
        "erde": ["snowy forest", "winter forest fog"],
        "luft": ["snowfall slow motion", "winter clouds timelapse"],
        "gold": ["christmas lights bokeh", "candle flame dark"],
        "rose": ["winter sunset pink sky", "snow pink sunset"],
        "amethyst": ["aurora borealis", "winter night sky stars"],
    },
    "fruehling": {
        "mitternacht": ["full moon night sky", "moon clouds spring night"],
        "wasser": ["spring rain drops water", "stream flowing forest"],
        "feuer": ["candle flame dark", "sunrise golden light"],
        "erde": ["cherry blossom tree", "spring flowers meadow"],
        "luft": ["clouds timelapse sky", "blossom petals wind"],
        "gold": ["golden sunrise field", "golden bokeh lights"],
        "rose": ["pink blossom branches", "pink sunset clouds"],
        "amethyst": ["milky way night sky", "lavender field"],
    },
    "sommer": {
        "mitternacht": ["full moon summer night", "moon over sea night"],
        "wasser": ["ocean waves sunset", "water reflection moonlight"],
        "feuer": ["campfire embers night", "sun rays summer"],
        "erde": ["summer meadow wind", "wheat field sunset"],
        "luft": ["summer clouds timelapse", "starry sky timelapse"],
        "gold": ["golden hour field", "sunset sea golden"],
        "rose": ["pink sunset clouds", "summer sunset sky"],
        "amethyst": ["milky way summer", "galaxy stars"],
    },
    "herbst": {
        "mitternacht": ["full moon autumn night", "moon clouds night"],
        "wasser": ["rain on window", "autumn lake fog"],
        "feuer": ["fireplace flames dark", "candle flame dark"],
        "erde": ["autumn leaves forest", "foggy forest autumn"],
        "luft": ["falling autumn leaves", "clouds timelapse sky"],
        "gold": ["golden autumn leaves", "candle flame dark"],
        "rose": ["autumn sunset pink", "pink sunset clouds"],
        "amethyst": ["milky way night sky", "starry night autumn"],
    },
}
SAISON_MONATE = {12: "winter", 1: "winter", 2: "winter", 3: "fruehling", 4: "fruehling", 5: "fruehling",
                 6: "sommer", 7: "sommer", 8: "sommer", 9: "herbst", 10: "herbst", 11: "herbst"}
SAISON_NAME = {"winter": "Winter", "fruehling": "Frühling", "sommer": "Sommer", "herbst": "Herbst"}


def saison(post: dict) -> str:
    """Jahreszeit am Tag des Reels (sonst heute)."""
    from datetime import date as _date
    tag = post.get("geplant_fuer") if isinstance(post, dict) else None
    if isinstance(tag, str):
        try:
            tag = _date.fromisoformat(tag[:10])
        except ValueError:
            tag = None
    return SAISON_MONATE[(tag or _date.today()).month]


# alte Tabelle (ohne Jahreszeit) bleibt fuer Aufrufer, die sie noch nutzen
SUCHEN = SAISON_SUCHEN["herbst"]
STANDARD = ["starry night sky timelapse", "night sky stars"]


def schluessel() -> str:
    return (os.environ.get("PEXELS_API_KEY") or "").strip()


def pixabay_schluessel() -> str:
    return (os.environ.get("PIXABAY_API_KEY") or "").strip()


def anteil() -> float:
    try:
        return max(0.0, min(1.0, float(os.environ.get("STOCK_ANTEIL", "1"))))     # 13.12.: alle Reels mit echtem Video
    except ValueError:
        return 1.0


def aktiv() -> bool:
    return bool(schluessel() or pixabay_schluessel())


def _platz_nr(post) -> int:
    """Laufende Nummer der Reels: je Tag zwei Plaetze (1. und 2. Reel) -- damit sich echt/gezeichnet gleichmaessig abwechseln."""
    from datetime import date as _date
    tag = post.get("geplant_fuer") if isinstance(post, dict) else None
    if isinstance(tag, str):
        try:
            tag = _date.fromisoformat(tag[:10])
        except ValueError:
            tag = None
    if isinstance(tag, _date):
        zweites = ((post.get("meta") or {}).get("reel_nr") == 2)
        return tag.toordinal() + (1 if zweites else 0)
    return int((post.get("id") if isinstance(post, dict) else post) or 0)


def soll_echt(post) -> bool:
    """Bekommt dieses Reel ein echtes Video? Gleichmaessig verteilt (bei 0.5: jeden Tag genau eines der beiden Reels,
    abwechselnd das erste und das zweite); fest je Tag und Platz, damit es beim Neu-Erstellen gleich bleibt."""
    if not aktiv():
        return False
    a = anteil()
    if a >= 1:
        return True
    if a <= 0:
        return False
    n = _platz_nr(post)
    return int((n + 1) * a) - int(n * a) == 1


def beste_datei(video: dict) -> dict | None:
    """Hochformat-Datei mit 1280..2160 Pixel Hoehe (am liebsten ~1920), sonst die groesste brauchbare."""
    dateien = [f for f in video.get("video_files") or [] if f.get("link") and f.get("height") and f.get("width")]
    hoch = [f for f in dateien if f["height"] > f["width"] and 1280 <= f["height"] <= 2160]
    if hoch:
        return min(hoch, key=lambda f: abs(f["height"] - 1920))
    # Querformat: die Datei um 1080 Zeilen (Pixabay "medium") -- 4K-Dateien sind oft ueber 60 MB, der Download brach ab
    # und das Reel fiel still auf die gezeichnete Szene zurueck (30.11.)
    quer = [f for f in dateien if 720 <= min(f["height"], f["width"]) <= 1440]
    return min(quer, key=lambda f: abs(min(f["height"], f["width"]) - 1080)) if quer else None


# KI-erzeugte Videos (Pixabay markiert sie in den Stichwörtern): Facebook stufte am 15.12. ein Reel als „realistische
# KI-Inhalte ohne Label“ ein und zeigte es niemandem Neuen mehr -- darum nur echte Aufnahmen (Wunsch Attila 16.12.)
KI_WOERTER = ("ai generated", "ai-generated", "generated", "artificial intelligence", "midjourney", "stable diffusion",
              "dall-e", "sora", "runway", "kling", "ai art", "ai video", "neural")


# Menschen im Bild (21.12.: im Fiastyúk-Reel lief eine Person durch den Nebel) -- nur Natur und Himmel
MENSCH_WOERTER = ("person", "people", "man", "woman", "girl", "boy", "child", "human", "silhouette", "walking", "walker",
                  "hiker", "couple", "lady", "guy", "portrait", "face", "hand", "hands", "family", "crowd", "dancer")


def ist_mensch_treffer(h: dict) -> bool:
    tags = [t.strip().lower() for t in str(h.get("tags") or "").split(",")]
    return any(w in t.split() for t in tags for w in MENSCH_WOERTER)


def ist_ki_treffer(h: dict) -> bool:
    tags = [t.strip().lower() for t in str(h.get("tags") or "").split(",")]
    return any(t == "ai" or any(w in t for w in KI_WOERTER) for t in tags) or bool(h.get("isAiGenerated"))


def ist_ki(video_id: str, timeout: float = 15) -> bool:
    """Prüft ein schon gewähltes Pixabay-Video (id „pb123“) nachträglich. Fehler → False (nicht blockieren)."""
    vid = str(video_id or "")
    if not vid.startswith("pb") or not pixabay_schluessel():
        return False
    try:
        r = requests.get(PIXABAY_API, params={"key": pixabay_schluessel(), "id": vid[2:]}, timeout=timeout)
        r.raise_for_status()
        return any(ist_ki_treffer(h) for h in (r.json() or {}).get("hits") or [])
    except Exception:  # noqa: BLE001
        return False


def suche_pixabay(begriff: str, timeout: float = 15) -> list[dict]:
    """Pixabay-Treffer im selben Aufbau wie Pexels ({"id", "duration", "url", "video_files": [...]})."""
    r = requests.get(PIXABAY_API, params={"key": pixabay_schluessel(), "q": begriff, "video_type": "film",
                                          "safesearch": "true", "per_page": 20}, timeout=timeout)
    r.raise_for_status()
    out = []
    for h in (r.json() or {}).get("hits") or []:
        if (h.get("duration") or 0) < 8 or ist_ki_treffer(h) or ist_mensch_treffer(h):
            continue
        dateien = [{"link": v.get("url"), "width": v.get("width"), "height": v.get("height")}
                   for v in (h.get("videos") or {}).values() if v and v.get("url")]
        out.append({"id": f"pb{h.get('id')}", "duration": h.get("duration"), "url": h.get("pageURL"), "video_files": dateien})
    return out


def suche(begriff: str, timeout: float = 15) -> list[dict]:
    if not schluessel():
        return suche_pixabay(begriff, timeout)
    r = requests.get(API, params={"query": begriff, "orientation": "portrait", "size": "medium", "per_page": 15},
                     headers={"Authorization": schluessel()}, timeout=timeout)
    r.raise_for_status()
    return [v for v in (r.json() or {}).get("videos") or [] if (v.get("duration") or 0) >= 8]


def ordner() -> str:
    pfad = os.environ.get("STOCK_DIR") or "/tmp/soraya-stock"
    os.makedirs(pfad, exist_ok=True)
    return pfad


THEMA = {"mitternacht": "Mond", "wasser": "Meer", "feuer": "Glut/Kerze", "erde": "Wald", "luft": "Himmel",
         "gold": "Kerzenlicht", "rose": "Abendwolken", "amethyst": "Galaxie"}


def waehle(post: dict, farbwelt: str, ausschliessen: set[str] | None = None, versatz: int = 0,
           erzwingen: bool = False) -> dict | None:
    """Ein passendes echtes Video aussuchen (ohne Download): {"id", "quelle", "link", "hoehe", "thema"} oder None.
    ausschliessen: Video-IDs, die schon andere Reels haben (15.12.: zwei Reels mit demselben Video); versatz: fuer
    „Anderes Video“ im Content Studio (naechster Treffer bzw. der andere Suchbegriff)."""
    seed = int(post.get("id") or 0) + int(versatz)
    if not erzwingen and not soll_echt(post):
        return None
    ausschliessen = {str(x) for x in (ausschliessen or set())}
    try:
        jz = saison(post)
        begriffe = SAISON_SUCHEN[jz].get(farbwelt, STANDARD)
        videos = []
        for k in range(len(begriffe)):                     # erst der Begriff dieses Reels, dann die anderen
            treffer = [v for v in suche(begriffe[(seed + k) % len(begriffe)]) if str(v.get("id")) not in ausschliessen]
            if treffer:
                videos = treffer
                break
        if not videos:
            return None
        v = videos[(seed // len(begriffe)) % len(videos)]
        datei = beste_datei(v)
        if not datei:
            return None
        return {"id": v["id"], "quelle": v.get("url") or "", "link": datei["link"], "hoehe": datei.get("height"),
                "thema": f"{THEMA.get(farbwelt, 'Nachthimmel')} · {SAISON_NAME[jz]}", "begriff": begriffe[seed % len(begriffe)]}
    except Exception as e:  # noqa: BLE001
        print(f"[Stock] kein echtes Video: {type(e).__name__}: {str(e)[:120]}", flush=True)
        return None


def datei(wahl: dict) -> str | None:
    """Lokaler Pfad des gewaehlten Videos (bei Bedarf herunterladen) -- None bei Fehler. Schon gemerkte Plaene mit einer
    grossen Pixabay-Datei (_large) werden auf die mittlere Fassung (_medium) umgelenkt."""
    link = str(wahl.get("link") or "")
    if "_large." in link or "_large?" in link:
        wahl = {**wahl, "link": link.replace("_large", "_medium"), "hoehe": 1080}
    pfad = _laden(wahl)
    if pfad is None and wahl.get("link") != link and link:
        pfad = _laden({**wahl, "link": link})            # falls es keine mittlere Fassung gibt
    return pfad


def _laden(wahl: dict) -> str | None:
    try:
        pfad = os.path.join(ordner(), f"stock-{wahl['id']}-{wahl.get('hoehe')}.mp4")
        if not os.path.exists(pfad):
            with requests.get(wahl["link"], stream=True, timeout=60) as r:
                r.raise_for_status()
                groesse, tmp = 0, pfad + ".teil"
                with open(tmp, "wb") as f:
                    for stueck in r.iter_content(1 << 16):
                        groesse += len(stueck)
                        if groesse > 90 * 1024 * 1024:          # zu gross -> lieber gezeichnet
                            raise ValueError("Video zu gross")
                        f.write(stueck)
                os.replace(tmp, pfad)
        return pfad
    except Exception as e:  # noqa: BLE001
        print(f"[Stock] Download fehlgeschlagen: {type(e).__name__}: {str(e)[:120]}", flush=True)
        return None


def fuer_reel(post: dict, farbwelt: str) -> dict | None:
    """{"pfad", "id", "quelle"} eines passenden echten Videos -- oder None (dann gezeichnete Szene)."""
    wahl = waehle(post, farbwelt)
    pfad = datei(wahl) if wahl else None
    return {"pfad": pfad, "id": wahl["id"], "quelle": wahl["quelle"] or "pexels"} if pfad else None
