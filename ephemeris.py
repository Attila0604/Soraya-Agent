"""
ephemeris.py -- Sternstand zur ECHTEN Veroeffentlichungszeit (Content Studio v2, Auftrag Attila 18.12.2026)

Die Engine liefert die Ereignisse des Tages. Ein Post erscheint aber um 05:00, 12:00 oder 16:00 -- bis dahin kann der
Mond schon das Zeichen gewechselt haben. Darum rechnet der Agent selbst nach: pyswisseph mit der Moshier-Ephemeride
(keine Dateien noetig), Zeitzone Europe/Budapest.

- stand(dt): Planeten mit Zeichen/Grad/Rueckläufigkeit zu einem Zeitpunkt
- aspekte(dt): Winkel mit Orbis <= 6° (Mond <= 8°)
- ereignisse(von, bis): Mondphasen, Zeichenwechsel, Stationen, enge Mond-Begegnungen mit Uhrzeit
- text(zeiten, sprache): Block fuer Auftrag und Lektorat ("STERNSTAND ZUR VEROEFFENTLICHUNG")
- befunde(post, dt, sprache): feste Pruefung -- Mondzeichen zur Uhrzeit, „bolygó“ fuer den Mond, Rueckläufigkeit
"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import swisseph as swe

TZ = ZoneInfo("Europe/Budapest")
FLAGS = swe.FLG_MOSEPH | swe.FLG_SPEED
KOERPER = [("Sun", swe.SUN), ("Moon", swe.MOON), ("Mercury", swe.MERCURY), ("Venus", swe.VENUS), ("Mars", swe.MARS),
           ("Jupiter", swe.JUPITER), ("Saturn", swe.SATURN), ("Uranus", swe.URANUS), ("Neptune", swe.NEPTUNE),
           ("Pluto", swe.PLUTO)]
ZEICHEN = ["Ari", "Tau", "Gem", "Can", "Leo", "Vir", "Lib", "Sco", "Sag", "Cap", "Aqu", "Pis"]
ASPEKTE = [("conjunction", 0), ("sextile", 60), ("square", 90), ("trine", 120), ("opposition", 180)]
ORBIS, ORBIS_MOND = 6.0, 8.0

NAMEN = {
    "hu": {"Sun": "Nap", "Moon": "Hold", "Mercury": "Merkúr", "Venus": "Vénusz", "Mars": "Mars", "Jupiter": "Jupiter",
           "Saturn": "Szaturnusz", "Uranus": "Uránusz", "Neptune": "Neptunusz", "Pluto": "Plútó"},
    "de": {"Sun": "Sonne", "Moon": "Mond", "Mercury": "Merkur", "Venus": "Venus", "Mars": "Mars", "Jupiter": "Jupiter",
           "Saturn": "Saturn", "Uranus": "Uranus", "Neptune": "Neptun", "Pluto": "Pluto"},
}
ZEICHEN_NAMEN = {
    "hu": ["Kos", "Bika", "Ikrek", "Rák", "Oroszlán", "Szűz", "Mérleg", "Skorpió", "Nyilas", "Bak", "Vízöntő", "Halak"],
    "de": ["Widder", "Stier", "Zwillinge", "Krebs", "Löwe", "Jungfrau", "Waage", "Skorpion", "Schütze", "Steinbock",
           "Wassermann", "Fische"],
}
ART_DE = {"conjunction": "Konjunktion (treffen sich)", "sextile": "Sextil (harmonisch)", "square": "Quadrat (Spannung)",
          "trine": "Trigon (harmonisch)", "opposition": "Opposition (gegenüber)"}
PHASEN = [(0, "Neumond"), (90, "zunehmender Halbmond (Erstes Viertel)"), (180, "Vollmond"),
          (270, "abnehmender Halbmond (Letztes Viertel)")]


def _jd(dt: datetime) -> float:
    u = dt.astimezone(ZoneInfo("UTC"))
    return swe.julday(u.year, u.month, u.day, u.hour + u.minute / 60 + u.second / 3600)


def _aus_jd(jd: float) -> datetime:
    j, m, t, h = swe.revjul(jd)
    basis = datetime(j, m, t, tzinfo=ZoneInfo("UTC")) + timedelta(hours=h)
    return basis.astimezone(TZ)


def lokal(tag: date, uhr: str | None) -> datetime:
    """'05:00' am Tag -> datetime in Budapest (fehlt die Uhrzeit: 12:00)."""
    try:
        h, m = (int(x) for x in str(uhr or "12:00").split(":")[:2])
    except ValueError:
        h, m = 12, 0
    return datetime.combine(tag, time(h, m), TZ)


def _lon(jd: float, nr: int) -> tuple[float, float]:
    r, _ = swe.calc_ut(jd, nr, FLAGS)
    return r[0] % 360, r[3]


def stand(dt: datetime) -> dict:
    jd = _jd(dt)
    out = {}
    for name, nr in KOERPER:
        lon, speed = _lon(jd, nr)
        out[name] = {"lon": lon, "zeichen": ZEICHEN[int(lon // 30)], "grad": lon % 30, "rueck": speed < 0, "speed": speed}
    sonne, mond = out["Sun"]["lon"], out["Moon"]["lon"]
    out["_phase"] = {"winkel": (mond - sonne) % 360,
                     "licht": round((1 - __import__("math").cos(__import__("math").radians((mond - sonne) % 360))) / 2 * 100)}
    return out


def _abstand(a: float, b: float) -> float:
    d = abs(a - b) % 360
    return 360 - d if d > 180 else d


def aspekte(dt: datetime) -> list[dict]:
    s = stand(dt)
    namen = [k for k, _ in KOERPER]
    out = []
    for i, a in enumerate(namen):
        for b in namen[i + 1:]:
            d = _abstand(s[a]["lon"], s[b]["lon"])
            grenze = ORBIS_MOND if "Moon" in (a, b) else ORBIS
            for art, w in ASPEKTE:
                orb = abs(d - w)
                if orb <= grenze:
                    out.append({"a": a, "b": b, "aspect": art, "orb": round(orb, 1)})
    return sorted(out, key=lambda x: x["orb"])


def _suche(f, von: datetime, bis: datetime, schritt: timedelta) -> list[datetime]:
    """Zeitpunkte, an denen f (stetig, Werte -180..180) das Vorzeichen wechselt -- per Halbierung auf ~1 Minute genau."""
    treffer = []
    t, alt = von, f(von)
    while t < bis:
        n = min(t + schritt, bis)
        neu = f(n)
        if alt is not None and neu is not None and alt * neu < 0 and abs(alt - neu) < 180:
            a, b = t, n
            fa = alt
            while (b - a) > timedelta(minutes=1):
                m = a + (b - a) / 2
                fm = f(m)
                if fa * fm <= 0:
                    b = m
                else:
                    a, fa = m, fm
            treffer.append(b)
        t, alt = n, neu
    return treffer


def _wrap(x: float) -> float:
    return (x + 180) % 360 - 180


def ereignisse(von: datetime, bis: datetime) -> list[dict]:
    """Mondphasen, Zeichenwechsel (alle Planeten), Stationen und enge Mond-Begegnungen zwischen von und bis."""
    out = []
    for w, name in PHASEN:
        f = lambda t, w=w: _wrap((_lon(_jd(t), swe.MOON)[0] - _lon(_jd(t), swe.SUN)[0]) - w)   # noqa: E731
        for z in _suche(f, von, bis, timedelta(hours=3)):
            out.append({"art": "phase", "zeit": z, "text": name, "zeichen": ZEICHEN[int(_lon(_jd(z), swe.MOON)[0] // 30)]})
    for name, nr in KOERPER:
        schritt = timedelta(hours=2) if name == "Moon" else timedelta(hours=12)
        for grenze in range(0, 360, 30):
            f = lambda t, nr=nr, g=grenze: _wrap(_lon(_jd(t), nr)[0] - g)   # noqa: E731
            for z in _suche(f, von, bis, schritt):
                lon, sp = _lon(_jd(z + timedelta(minutes=5)), nr)
                out.append({"art": "ingress", "zeit": z, "planet": name, "zeichen": ZEICHEN[int(lon // 30)], "rueck": sp < 0})
        if name not in ("Sun", "Moon"):
            for z in _suche(lambda t, nr=nr: _lon(_jd(t), nr)[1] * 100, von, bis, timedelta(hours=12)):
                lon, sp = _lon(_jd(z + timedelta(hours=6)), nr)
                out.append({"art": "station", "zeit": z, "planet": name, "zeichen": ZEICHEN[int(lon // 30)],
                            "richtung": "rückläufig" if sp < 0 else "direktläufig"})
    for name, nr in KOERPER[2:]:            # Mond trifft einen Planeten (Konjunktion, exakt)
        f = lambda t, nr=nr: _wrap(_lon(_jd(t), swe.MOON)[0] - _lon(_jd(t), nr)[0])   # noqa: E731
        for z in _suche(f, von, bis, timedelta(hours=2)):
            out.append({"art": "mond_konj", "zeit": z, "planet": name, "zeichen": ZEICHEN[int(_lon(_jd(z), nr)[0] // 30)]})
    return sorted(out, key=lambda e: e["zeit"])


def mondphasen(von: datetime, bis: datetime) -> list[tuple[datetime, str]]:
    """Exakte Neu- und Vollmonde: [(Zeit, 'new_moon'|'full_moon')] (fuer den Abo-Kalender)."""
    out = []
    for w, name in ((0, "new_moon"), (180, "full_moon")):
        f = lambda t, w=w: _wrap((_lon(_jd(t), swe.MOON)[0] - _lon(_jd(t), swe.SUN)[0]) - w)   # noqa: E731
        out += [(z, name) for z in _suche(f, von, bis, timedelta(hours=6))]
    return sorted(out)


def exakte_aspekte(von: datetime, bis: datetime) -> list[dict]:
    """Exakte Winkel zwischen Planeten (ohne Mond) im Zeitraum -- fuer Wochen- und Monatstexte."""
    planeten, out = [x for x in KOERPER if x[0] != "Moon"], []
    for i, (a, na) in enumerate(planeten):
        for b, nb in planeten[i + 1:]:
            for art, w in ASPEKTE:
                for ziel in {w, -w if w < 180 else w}:
                    f = lambda t, na=na, nb=nb, ziel=ziel: _wrap(_lon(_jd(t), na)[0] - _lon(_jd(t), nb)[0] - ziel)   # noqa: E731
                    out += [{"a": a, "b": b, "aspect": art, "zeit": z} for z in _suche(f, von, bis, timedelta(hours=24))]
    return sorted(out, key=lambda x: x["zeit"])


def _n(key: str, sprache: str) -> str:
    return NAMEN.get(sprache, NAMEN["de"]).get(key, key)


def _z(key: str, sprache: str) -> str:
    return ZEICHEN_NAMEN.get(sprache, ZEICHEN_NAMEN["de"])[ZEICHEN.index(key)]


def mond_wechsel(dt: datetime, stunden: int = 24) -> dict | None:
    """Naechster Zeichenwechsel des Mondes nach dt (innerhalb `stunden`)."""
    e = [x for x in ereignisse(dt, dt + timedelta(hours=stunden)) if x["art"] == "ingress" and x["planet"] == "Moon"]
    return e[0] if e else None


def ereignis_text(e: dict, sprache: str) -> str:
    wann = e["zeit"].strftime("%d.%m. %H:%M")
    if e["art"] == "phase":
        return f"{wann}: {e['text']} (Mond im Zeichen {_z(e['zeichen'], sprache)})"
    if e["art"] == "ingress":
        return f"{wann}: {_n(e['planet'], sprache)} wechselt in {_z(e['zeichen'], sprache)}" + (" (rückläufig)" if e["rueck"] else "")
    if e["art"] == "station":
        return f"{wann}: {_n(e['planet'], sprache)} wird {e['richtung']} ({_z(e['zeichen'], sprache)})"
    return f"{wann}: {_n('Moon', sprache)} trifft {_n(e['planet'], sprache)} (Konjunktion, {_z(e['zeichen'], sprache)})"


def text(zeiten: dict[str, datetime], sprache: str = "hu") -> str:
    """Block fuer Auftrag und Lektorat: Sternstand zu jeder Veroeffentlichungszeit + Ereignisse rund um den Tag."""
    if not zeiten:
        return ""
    namen = {"story": "Story", "post": "Feed-Post", "reel": "erstes Reel", "reel2": "zweites Reel"}
    zeilen = ["STERNSTAND ZUR VERÖFFENTLICHUNG (Swiss Ephemeris/Moshier, Ortszeit Budapest – nachgerechnet). Jeder Eintrag "
              "spricht über den Himmel ZU SEINER Uhrzeit: Was vorher war, in der Vergangenheit („ma reggel találkozott“), "
              "was noch kommt, als Ausblick („délután …“). Nur Winkel aus dieser Liste (Orbis höchstens 6°, Mond 8°)."]
    for platz, dt in sorted(zeiten.items(), key=lambda kv: kv[1]):
        s = stand(dt)
        mond = s["Moon"]
        w = mond_wechsel(dt, 30)
        teil = [f"- {namen.get(platz, platz)} {dt.strftime('%d.%m. %H:%M')}: Mond in {_z(mond['zeichen'], sprache)} "
                f"({mond['grad']:.0f}°), {s['_phase']['licht']} % beleuchtet"
                + (f"; Mond wechselt {w['zeit'].strftime('%d.%m. %H:%M')} in {_z(w['zeichen'], sprache)}" if w else "")]
        a = [x for x in aspekte(dt) if x["aspect"] != "conjunction" or x["orb"] <= ORBIS]
        if a:
            teil.append("  Winkel: " + "; ".join(f"{_n(x['a'], sprache)}–{_n(x['b'], sprache)} {ART_DE[x['aspect']]} "
                                                 f"{x['orb']}°" for x in a[:8]))
        rueck = [k for k, _ in KOERPER if s[k]["rueck"]]
        if rueck:
            teil.append("  Rückläufig: " + ", ".join(_n(k, sprache) for k in rueck))
        zeilen += teil
    erst = min(zeiten.values())
    tag = datetime.combine(erst.date(), time(0, 0), TZ)
    e = ereignisse(tag - timedelta(days=1), tag + timedelta(days=4))
    if e:
        zeilen.append("Ereignisse rund um den Tag (exakt, Ortszeit Budapest):")
        zeilen += [f"- {ereignis_text(x, sprache)}" for x in e]
    zeilen.append("WÖRTER: Der Mond ist kein Planet („bolygó“) – „a Hold“, „égitest“, beim Krebs „uralkodód, a Hold“. "
                  "„összeér / találkozik“ nur bei Konjunktion, „harmonikus“ = Sextil/Trigon, „feszültség“ = Quadrat. "
                  "„a Napod / a Vénuszod“ = Geburtshoroskop, nicht der heutige Himmel. Was jeden Monat passiert (Mond trifft "
                  "Saturn, Halbmond …), ist nie „ritka“.")
    return "\n".join(zeilen)


# ---------------------------------------------------------------------------
# Pruefung im Code (nur Ungarisch: Mondzeichen, „bolygó“, Rueckläufigkeit)
# ---------------------------------------------------------------------------
ASTRO = "Astrologie"
_HU_STAMM = {"Kos": "Kos", "Bika": "Bik", "Ikrek": "Ikr", "Rák": "Rák", "Oroszlán": "Oroszlán", "Szűz": "Szűz",
             "Mérleg": "Mérleg", "Skorpió": "Skorpió", "Nyilas": "Nyilas", "Bak": "Bak", "Vízöntő": "Vízöntő",
             "Halak": "Hal"}
_HU_IN = re.compile(r"\bHold(?:ja)?\b[^.!?\n]{0,40}?\s(?:a\s+|az\s+)?(Kos|Bik|Ikr|Rák|Oroszlán|Szűz|Mérleg|Skorpió|Nyilas|Bak|"
                    r"Vízöntő|Hal)\w*?(ban|ben|ba|be)\b")
_HU_BOLYGO = re.compile(r"\bHold\w*\b[^.!?\n]{0,30}\bbolygó|\bbolygó\w*,?\s+a\s+Hold\b", re.IGNORECASE)
_HU_RUECK = re.compile(r"(Merkúr|Vénusz|Mars|Jupiter|Szaturnusz|Uránusz|Neptunusz|Plútó)\w*[^.!?\n]{0,40}"
                       r"(retrográd|visszafelé|hátrafelé)", re.IGNORECASE)
_HU_PLANET = {v: k for k, v in NAMEN["hu"].items()}


def _alle_texte(post: dict) -> str:
    sk = post.get("skript") or {}
    teile = [post.get("titel"), post.get("untertitel"), post.get("text"), sk.get("hook")] + list(sk.get("einblendungen") or [])
    teile += [(post.get("meta") or {}).get("fb_beschreibung"), post.get("fb_beschreibung")]
    teile += [f"{f.get('titel') or ''}. {f.get('text') or ''}" for f in (post.get("_folien") or []) if isinstance(f, dict)]
    return "\n".join(str(t) for t in teile if t)


def befunde(post: dict, dt: datetime | None, sprache: str) -> list[str]:
    if sprache != "hu" or dt is None:
        return []
    alles = _alle_texte(post)
    s = stand(dt)
    out = []
    mond = _z(s["Moon"]["zeichen"], "hu")
    w = mond_wechsel(datetime.combine(dt.date(), time(0, 0), TZ), 48)
    erlaubt = {mond}
    if w and w["zeit"].date() <= dt.date() + timedelta(days=1):
        erlaubt.add(_z(w["zeichen"], "hu"))         # „holnap a Hold a Bakba lép“ / heute spaeter
    vorher = s and _z(stand(dt - timedelta(hours=18))["Moon"]["zeichen"], "hu")
    erlaubt.add(vorher)                              # „ma reggel még a Kosban járt“
    for m in _HU_IN.finditer(alles):
        name = next(k for k, v in _HU_STAMM.items() if v == m.group(1))
        if name not in erlaubt:
            out.append(f"{ASTRO}: „{m.group(0)}“ – um {dt.strftime('%H:%M')} steht der Mond in {mond}"
                       + (f" (wechselt {w['zeit'].strftime('%d.%m. %H:%M')} in {_z(w['zeichen'], 'hu')})" if w else "")
                       + " – siehe STERNSTAND ZUR VERÖFFENTLICHUNG")
    m = _HU_BOLYGO.search(alles)
    if m:
        out.append(f"{ASTRO}: „{m.group(0)}“ – der Mond ist kein Planet („bolygó“): „a Hold“, „égitest“")
    stationen = [x for x in ereignisse(dt - timedelta(days=3), dt + timedelta(days=3)) if x["art"] == "station"]
    for m in _HU_RUECK.finditer(alles):
        key = next((k for v, k in _HU_PLANET.items() if m.group(1).lower().startswith(v.lower())), None)
        if key and not s[key]["rueck"] and not any(x["planet"] == key for x in stationen):
            out.append(f"{ASTRO}: „{m.group(0)}“ – {m.group(1)} ist um {dt.strftime('%d.%m. %H:%M')} nicht rückläufig")
    return list(dict.fromkeys(out))
