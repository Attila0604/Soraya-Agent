"""
abo_bild.py -- eigene, edle Bilder fuer Abo-Beitraege (Wunsch Attila 23.12. „professionell“).

Je Format ein eigenes Motiv: woche = Tierkreis-Ring mit Mond, monat = Zahl des Monats, ritual = grosser Neu-/Vollmond,
traum = Feder/Schmetterling, frage = Auge, start = Portal (Ankuendigung). Beim Wochenhoroskop zusaetzlich 4 Folien mit je
3 Sternzeichen (meta.abo_zeichen = 12 kurze Saetze). Nie ein Werbe-Knopf. Aufgerufen aus medien.bild/folie.
"""
from __future__ import annotations

import math

from PIL import Image, ImageDraw

VERSION = "abo-1"
PALETTE = {"woche": "mitternacht", "monat": "nacht", "ritual": "mitternacht", "traum": "amethyst", "frage": "wissen",
           "start": "nacht"}
GOLD = (233, 207, 156)          # ein Gold fuer alle Abo-Bilder (Wiedererkennung)
SYMBOL = {"traum": "feder", "frage": "auge"}
ZEICHEN = ["Kos", "Bika", "Ikrek", "Rák", "Oroszlán", "Szűz", "Mérleg", "Skorpió", "Nyilas", "Bak", "Vízöntő", "Halak"]


def ist_abo(post: dict) -> bool:
    return bool((post.get("meta") or {}).get("abo_format"))


def zeichen_saetze(post: dict) -> list[str]:
    z = (post.get("meta") or {}).get("abo_zeichen") or []
    return [str(x) for x in z] if len(z) == 12 else []


def anzahl(post: dict) -> int:
    return 5 if zeichen_saetze(post) else 1


def _grund(post: dict, W: int, H: int, story: bool, saat: int):
    import medien as md
    fmt = post["meta"]["abo_format"]
    pal = PALETTE.get(fmt, "nacht")
    akzent = GOLD
    lw = md.hintergrund(W, H, saat, story, md.SS, pal)
    d = ImageDraw.Draw(lw, "RGBA")
    md.rahmen(d, W, H, md.SS, akzent)
    # Eckverzierungen: kleine Rauten auf dem Rahmen
    m = md.SS
    for x in (30, W - 30):
        for y in (H / 2,):
            d.polygon([((x + dx) * m, (y + dy) * m) for dx, dy in ((0, -11), (8, 0), (0, 11), (-8, 0))], fill=akzent + (230,))
    return md, lw, d, akzent


def _tierkreis(md, lw, d, cx, cy, r, akzent, mond) -> None:
    """Ring mit den 12 Zeichen, innen der echte Mond des Tages."""
    m = md.SS
    for rr, a, b in ((r, 200, 2.2), (r * 0.74, 130, 1.4), (r * 1.04, 60, 1)):
        d.ellipse([(cx - rr) * m, (cy - rr) * m, (cx + rr) * m, (cy + rr) * m], outline=akzent + (a,), width=max(1, int(b * m)))
    font = md.schrift("zeichen", r * 0.17 * m)
    for i in range(12):
        w = math.radians(-90 + 30 * i)
        d.text(((cx + r * 0.87 * math.cos(w)) * m, (cy + r * 0.87 * math.sin(w)) * m), md.ZEICHEN_GLYPHE[i], font=font,
               fill=akzent + (255,), anchor="mm")
        t = math.radians(-75 + 30 * i)
        d.line([((cx + r * 0.74 * math.cos(t)) * m, (cy + r * 0.74 * math.sin(t)) * m),
                ((cx + r * math.cos(t)) * m, (cy + r * math.sin(t)) * m)], fill=akzent + (90,), width=max(1, int(1.2 * m)))
    _mond(md, lw, cx, cy, r * 0.5, *mond)


def _mond(md, lw, cx, cy, r, phase, licht) -> None:
    m = md.SS
    schein = md.mond_schein(r * m, phase, licht)
    md.aufkleben(lw, schein, (cx * m - schein.width / 2, cy * m - schein.height / 2))
    b = md.mond(r * m, phase, licht)
    md.aufkleben(lw, b, (cx * m - b.width / 2, cy * m - b.height / 2))


def _phase(md, post: dict) -> tuple:
    from datetime import date
    meta = post.get("meta") or {}
    if meta.get("abo_phase") == "full_moon":
        return 4, 100
    if meta.get("abo_phase") == "new_moon":
        return 1, 9                 # junge Sichel statt dunkler Scheibe (wie bei den Reels)
    try:
        return md.mond_am(date.fromisoformat(str(meta.get("abo_tag"))[:10]))
    except ValueError:
        return 2, 50


def bild(post: dict, story: bool = False) -> Image.Image:
    W, H = 1080, 1920 if story else 1350
    md, lw, d, akzent = _grund(post, W, H, story, int(post.get("id") or 1) * 7)
    m, meta = md.SS, post["meta"]
    fmt = meta["abo_format"]
    md._etikett(d, meta.get("etikett") or "Csak előfizetőknek", W / 2, 236 if story else 96, m, akzent)
    r = 270 if story else 235
    cy = 720 if story else 440
    if fmt == "woche":
        _tierkreis(md, lw, d, W / 2, cy, r, akzent, _phase(md, post))
    elif fmt == "monat":
        d2 = r * 0.72
        for rr, a in ((r, 60), (d2 + 26, 120)):
            d.ellipse([(W / 2 - rr) * m, (cy - rr) * m, (W / 2 + rr) * m, (cy + rr) * m], outline=akzent + (a,), width=max(1, int(1.5 * m)))
        for i in range(48):          # feiner Strahlenkranz
            w = math.radians(7.5 * i)
            a, b = d2 + 40, r - (10 if i % 2 else 26)
            d.line([((W / 2 + a * math.cos(w)) * m, (cy + a * math.sin(w)) * m), ((W / 2 + b * math.cos(w)) * m, (cy + b * math.sin(w)) * m)],
                   fill=akzent + (120,), width=max(1, int(1.4 * m)))
        md._medaillon(d, W / 2, cy, d2, m, akzent, zahl=meta.get("abo_zahl") or "")
    elif fmt == "ritual":
        _mond(md, lw, W / 2, cy, r * 0.8, *_phase(md, post))
    elif fmt == "start":
        z = md.portal(int(r * 1.9 * m))
        s = r * 1.9 * m / 312
        md.aufkleben(lw, z, (W * m / 2 - 256 * s, (cy - r * 0.95) * m - 112 * s))
    else:
        md._symbol_held(lw, d, SYMBOL.get(fmt, "mond"), W / 2, cy, r * 0.8, m, akzent, "siegel")
    d = ImageDraw.Draw(lw, "RGBA")
    tt = md.messe_text(post.get("titel") or "", breite=W - 180, groesse=104 if story else 94, name="cormorant", max_zeilen=3, min_groesse=58)
    y = cy + r + (110 if story else 70)
    md.zeichne_text(d, tt, W / 2, y, "#F6E3B4", m)
    y += tt["hoehe"] + 34
    if post.get("untertitel"):
        d.line([((W / 2 - 40) * m, y * m), ((W / 2 + 40) * m, y * m)], fill=akzent + (160,), width=max(1, int(2 * m)))
        ut = md.messe_text(post["untertitel"], breite=W - 220, groesse=40, name="inter400", zeilenhoehe=1.35, max_zeilen=2, min_groesse=30)
        md.zeichne_text(d, ut, W / 2, y + 28, "#D9CFEA", m)
    md.marke(lw, W, H, story, "hu", m, "")
    return lw.resize((W, H), Image.LANCZOS)


def folie(post: dict, nr: int) -> Image.Image:
    """Bild 2–5 des Wochenhoroskops: je 3 Sternzeichen mit einem kurzen Satz."""
    saetze = zeichen_saetze(post)
    if nr <= 1 or not saetze or nr > 5:
        return bild(post)
    W, H = 1080, 1350
    md, lw, d, akzent = _grund(post, W, H, False, int(post.get("id") or 1) * 7 + nr)
    m = md.SS
    md._seitenzahl(d, W, m, akzent, nr, 5)
    start = (nr - 2) * 3
    hoehe, oben = 318, 150
    for k in range(3):
        i, y = start + k, oben + k * (hoehe + 22)
        d.rounded_rectangle([84 * m, y * m, (W - 84) * m, (y + hoehe) * m], radius=30 * m, fill=(255, 255, 255, 12),
                            outline=akzent + (95,), width=max(1, int(1.6 * m)))
        md._medaillon(d, 190, y + hoehe / 2, 66, m, akzent, glyphe=md.ZEICHEN_GLYPHE[i])
        t = md.messe_text(saetze[i], breite=W - 84 - 292 - 40, groesse=42, name="inter400", zeilenhoehe=1.32, max_zeilen=4, min_groesse=30, ausgleich=False)
        y0 = y + (hoehe - (50 + 24 + t["hoehe"])) / 2 + 46          # Name + Text zusammen senkrecht mittig
        d.text((292 * m, y0 * m), ZEICHEN[i], font=md.schrift("cormorant", 62 * m), fill=(246, 227, 180, 255), anchor="ls")
        font = md.schrift(t["name"], t["g"] * m)
        for j, z in enumerate(t["zeilen"]):
            d.text((292 * m, (y0 + 62 + j * t["g"] * t["zh"]) * m), z, font=font, fill=(239, 232, 248, 255), anchor="ls")
    md.gesperrt(d, "SORAYA", W * m / 2, (H - 92) * m, md.schrift("cinzel", 34 * m), 12 * m, akzent + (200,))
    return lw.resize((W, H), Image.LANCZOS)
