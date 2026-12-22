"""
format_pruefung.py -- feste Format- und Reichweiten-Regeln des Content Studio v2 (Auftrag Attila 18.12.2026), ohne KI.

Alle Befunde beginnen mit FORMAT ("Format") und gelten als hart (tagesplan.hart): der Eintrag wird gezielt neu
geschrieben, bis alles stimmt (hoechstens zweimal), erst dann kommt das Lektorat.

Je Eintrag (befunde):
- FB-Beschreibung: hoechstens 200 Zeichen inkl. Hashtags (len()), 3–5 Hashtags, immer #soraya
- Musik-Tipp bei Reels und Feed-Posts vorhanden
- Hashtags (Ungarisch): 3–5 (wie redaktion und FB-Beschreibung), immer #soraya
- Reel: genau 3 Einblendungen (12-Zeichen-Format: 12 Zeichen + 1 Abschlusszeile = 13), Hook nennt ein Sternzeichen,
  Hook hoechstens ~60 Zeichen (hart ab 80)
- Engagement-Koeder (Facebook stuft sonst herab): jelöld meg, oszd meg, küldd tovább/el, lájkold, ✅ … ❌, írd, hogy …
- „barátnő“, mehrere Einblendungen hintereinander mit „ma“, Wortwiederholung in aufeinanderfolgenden Zeilen (nur Hinweis),
  im 12-Zeichen-Reel zwei Zeichen mit gleichem Satzanfang
- App-Hinweis nur in der festen Form und nur an App-Tagen, nie „Link a bióban“, keine externen Links
Je Tag (tages_befunde): gleiche Schlussfrage, > 60 % gleiche Woerter, gleiches Hauptzeichen, gleiches
Sprichwort/gleicher Brauch (hagyomany.tages_befunde).
"""
from __future__ import annotations

import re

import hagyomany

FORMAT = "Format"
HINWEIS = "Hinweis"          # weicher Befund: steht im Content Studio, loest aber keinen neuen Versuch aus
FB_MAX = 200
HOOK_ZIEL, HOOK_MAX = 60, 80
ZWOELF = ("stopp", "woche")
FESTER_HOOK = {"woche", "stopp", "karte"}

ZEICHEN_HU = ["Kos", "Bika", "Ikrek", "Rák", "Oroszlán", "Szűz", "Mérleg", "Skorpió", "Nyilas", "Bak", "Vízöntő", "Halak"]
_STAMM_HU = ["Kos", "Bik", "Ikr", "Rák", "Oroszlán", "Szű?z", "Mérleg", "Skorpió", "Nyilas", "Bak", "Vízöntő", "Hal"]
_ZEICHEN_RE = re.compile(r"\b(" + "|".join(_STAMM_HU) + r")\w*", re.IGNORECASE)
_NICHT_ZEICHEN = re.compile(r"^(?:halad|halas|halaszt|halál|hall|halk|halm|kost|kosz|bakancs|baktat|rákos|rákerül|rákészül|"
                            r"bikin|rakás)", re.IGNORECASE)

KOEDER = {
    "hu": re.compile(r"jelöld meg|jelölj meg|oszd meg|küldd (?:tovább|el)|lájkold|✅.*❌|❌.*✅|írd,? hogy\b|"
                     r"írd (?:meg )?(?:a )?kommentben a jegyed|❤️ ha\b|ha igen,? ❤️|link a bióban|link a profilban", re.IGNORECASE),
    "de": re.compile(r"markiere|teile (?:das|diesen|es)|schick(?:e)? (?:es|das) weiter|like(?:n)?,? wenn|✅.*❌|"
                     r"schreib „?ja“?", re.IGNORECASE),
    "en": re.compile(r"tag (?:a friend|someone)|share (?:this|if)|send (?:this|it) to|like if|✅.*❌|type yes", re.IGNORECASE),
    "it": re.compile(r"tagga|condividi|invialo|metti mi piace|✅.*❌|scrivi sì", re.IGNORECASE),
}
_LINK = re.compile(r"https?://|www\.|\.com\b|\.hu\b", re.IGNORECASE)
_BARATNO = re.compile(r"\bbarátnő\w*", re.IGNORECASE)
_HASHTAG = re.compile(r"#[\wáéíóöőúüű]+", re.IGNORECASE)
APP_FORM = "azt a Soraya appban megnézheted"
_APP = re.compile(r"Soraya app|Google Play|Regisztráció", re.IGNORECASE)
_WORT = re.compile(r"[a-záéíóöőúüűäöüß]{4,}", re.IGNORECASE)
_STOPP = {"vagy", "hogy", "csak", "most", "neked", "nektek", "mert", "amit", "ami", "amely", "amelyet", "aztán", "még",
          "egy", "minden", "ezen", "ebben", "this", "that", "with", "your", "oder", "dein", "deine", "heute", "nicht",
          "mint", "lesz", "van", "volt", "már", "nem", "sem", "is", "meg", "ma", "majd", "pedig"}


def zeichen_in(text: str) -> list[str]:
    """Ungarische Sternzeichen in der Reihenfolge ihres Auftretens (mit Endungen: Kosok, Bikának, Halaknak …)."""
    out = []
    for m in _ZEICHEN_RE.finditer(text or ""):
        wort = m.group(0)
        if _NICHT_ZEICHEN.match(wort) or not wort[0].isupper():
            continue
        stamm = next(i for i, s in enumerate(_STAMM_HU) if re.match(s, wort, re.IGNORECASE))
        name = ZEICHEN_HU[stamm]
        if name not in out:
            out.append(name)
    return out


def _tags(post: dict) -> list[str]:
    h = post.get("hashtags")
    return [t for t in (h.split() if isinstance(h, str) else list(h or [])) if t.strip()]


def _hook(post: dict) -> str:
    sk = post.get("skript") or {}
    if post.get("art") == "reel":
        return (sk.get("hook") or "").strip()
    return (post.get("text") or "").strip().split("\n", 1)[0].strip()


def fb_beschreibung(post: dict) -> str:
    return str(post.get("fb_beschreibung") or (post.get("meta") or {}).get("fb_beschreibung") or "").strip()


def musik_tipp(post: dict) -> str:
    return str(post.get("musik_tipp") or (post.get("meta") or {}).get("musik_tipp") or "").strip()


def fb_reparieren(post: dict) -> bool:
    """Sichere Reparatur ohne KI: #soraya ergaenzen, ueberzaehlige Hashtags von hinten weg, bis <= 200 Zeichen.
    Gibt True zurueck, wenn sich etwas geaendert hat. Text kuerzen tut sie nicht (das macht der neue Versuch)."""
    alt = fb_beschreibung(post)
    if not alt:
        return False
    tags = _HASHTAG.findall(alt)
    rumpf = _HASHTAG.sub("", alt).rstrip()
    rumpf = re.sub(r"[ \t]+\n", "\n", rumpf).rstrip()
    if "#soraya" not in [t.lower() for t in tags]:
        tags = ["#soraya"] + tags
    tags = list(dict.fromkeys(tags))[:5]
    neu = (rumpf + "\n" + " ".join(tags)).strip()
    while len(neu) > FB_MAX and len(tags) > 3:
        tags = [t for t in tags if t.lower() == "#soraya"] + [t for t in tags if t.lower() != "#soraya"][:len(tags) - 2]
        neu = (rumpf + "\n" + " ".join(tags)).strip()
    if neu != alt:
        post["fb_beschreibung"] = neu
        return True
    return False


def _zeilen(post: dict) -> list[str]:
    return [str(z).strip() for z in ((post.get("skript") or {}).get("einblendungen") or []) if str(z).strip()]


def _woerter(t: str) -> set[str]:
    return {w.lower() for w in _WORT.findall(t or "")} - _STOPP


def _anfang(z: str) -> str:
    rest = z.split(":", 1)[1] if ":" in z else z
    w = re.findall(r"[\wáéíóöőúüű]+", rest.lower())
    return w[0] if w else ""


def befunde(post: dict, sprache: str, reel_format: str | None = None, app_tag: bool = True) -> list[str]:
    art = post.get("art")
    if art not in ("post", "reel", "story"):
        return []
    out: list[str] = []
    zweites = post.get("_reel_nr") == 2 or (post.get("meta") or {}).get("reel_nr") == 2
    fmt = reel_format if zweites else None
    sk = post.get("skript") or {}
    sichtbar = "\n".join(str(x) for x in [post.get("titel"), post.get("untertitel"), post.get("text"), sk.get("hook"),
                                          sk.get("schluss"), fb_beschreibung(post)] + _zeilen(post) if x)

    # --- Koeder, Links, App-Hinweis (alle Sprachen) ---
    m = KOEDER.get(sprache, KOEDER["en"]).search(sichtbar)
    if m:
        out.append(f"{FORMAT}: Facebook-Köder „{m.group(0)}“ – stattdessen EINE echte, offene Frage, auf die man gern "
                   "persönlich antwortet")
    m = _LINK.search(sichtbar)
    if m:
        out.append(f"{FORMAT}: externer Link „{m.group(0)}“ – keine Links im Post")
    if sprache == "hu" and _APP.search(post.get("text") or ""):
        if not app_tag or art != "post":
            out.append(f"{FORMAT}: App-Hinweis heute nicht (höchstens in jedem 3. Feed-Post) – weglassen")
        elif APP_FORM not in (post.get("text") or ""):
            out.append(f"{FORMAT}: App-Hinweis in der festen Form: „[Nutzen], {APP_FORM}. Ingyenes: …“")

    if art == "story":
        return out

    # --- FB-Beschreibung, Musik-Tipp, Hashtags ---
    fb = fb_beschreibung(post)
    if not fb:
        out.append(f"{FORMAT}: FB-Beschreibung fehlt (höchstens {FB_MAX} Zeichen inkl. 3–5 Hashtags, mit #soraya)")
    else:
        tags = _HASHTAG.findall(fb)
        if len(fb) > FB_MAX:
            out.append(f"{FORMAT}: FB-Beschreibung hat {len(fb)} Zeichen – höchstens {FB_MAX} inkl. Hashtags")
        if not 3 <= len(tags) <= 5:
            out.append(f"{FORMAT}: FB-Beschreibung hat {len(tags)} Hashtags – 3 bis 5")
        if "#soraya" not in [t.lower() for t in tags]:
            out.append(f"{FORMAT}: FB-Beschreibung ohne #soraya")
        if sprache == "hu" and not zeichen_in(_HASHTAG.sub("", fb)) and fmt not in FESTER_HOOK:
            out.append(f"{FORMAT}: FB-Beschreibung nennt kein Sternzeichen – der erste Satz spricht ein Zeichen an")
    if not musik_tipp(post) and art == "reel":
        out.append(f"{FORMAT}: Musik-Tipp fehlt (Suchbegriff für die Facebook-Musikbibliothek, z. B. „winter tale“)")
    if sprache == "hu":
        tags = _tags(post)
        if not 3 <= len(tags) <= 5:
            out.append(f"{FORMAT}: {len(tags)} Hashtags – 3 bis 5")
        if "#soraya" not in [t.lower() for t in tags]:
            out.append(f"{FORMAT}: Hashtags ohne #soraya")

    if sprache != "hu":
        return out

    # --- Hook-Formel (Ungarisch) ---
    hook = _hook(post)
    if fmt not in FESTER_HOOK:
        if not zeichen_in(hook):
            out.append(f"{FORMAT}: der Hook „{hook[:60]}“ nennt kein Sternzeichen – Formel „[Zeichen], + Geheimnis / alte "
                       "Weisheit / Himmelsereignis …“")
        if len(hook) > HOOK_MAX:
            out.append(f"{FORMAT}: Hook hat {len(hook)} Zeichen – höchstens ca. {HOOK_ZIEL}")

    # --- Stil ---
    m = _BARATNO.search(sichtbar)
    if m:
        out.append(f"{FORMAT}: „{m.group(0)}“ schließt Männer aus – „barát“ / „barátod“")

    # --- Reel-Zeilen ---
    if art == "reel":
        zeilen = _zeilen(post)
        if fmt in ZWOELF:
            zeichen_zeilen = [z for z in zeilen if zeichen_in(z.split(":")[0])]
            if len(zeichen_zeilen) != 12 or len(zeilen) != 13:
                out.append(f"{FORMAT}: 12-Zeichen-Reel braucht 13 Zeilen – 12 Zeichen (Kos bis Halak) und eine "
                           f"Abschlusszeile (z. B. „Melyik üzenet talált a szívedbe? ✨“), jetzt {len(zeilen)}")
            elif zeichen_in(zeilen[-1].split(":")[0]):
                out.append(f"{FORMAT}: die 13. Zeile ist die Abschlusszeile ohne Sternzeichen")
            if fmt == "stopp":
                anf = [_anfang(z) for z in zeichen_zeilen]
                doppelt = sorted({a for a in anf if a and anf.count(a) > 1})
                if doppelt:
                    out.append(f"{FORMAT}: im 12-Zeichen-Reel beginnen mehrere Zeichen gleich („{doppelt[0]} …“) – "
                               "jedes Zeichen mit eigenem Verb und Satzanfang")
        elif zeilen and len(zeilen) != 3:
            out.append(f"{FORMAT}: {len(zeilen)} Einblendungen – genau 3 (Fakt/Bild → Bedeutung → persönliche Botschaft)")
        if fmt not in ZWOELF:
            ma = [z for z in zeilen if re.match(r"^(?:\d\.\s*)?ma\b", z, re.IGNORECASE)]
            if len(ma) >= 2:
                out.append(f"{FORMAT}: {len(ma)} Einblendungen beginnen mit „ma“ – abwechseln")
            for a, b in zip(zeilen, zeilen[1:]):
                gleich = (_woerter(a) & _woerter(b)) - {z.lower() for z in ZEICHEN_HU}
                if gleich:      # nur Hinweis: ein bewusstes Echo („hazatalál“ → „hazatalál“) darf bleiben
                    out.append(f"{HINWEIS}: Wortwiederholung „{sorted(gleich)[0]}“ in zwei Zeilen hintereinander")
                    break
    return out


# ---------------------------------------------------------------------------
# Tages-Pruefung (alle Eintraege einer Sprache)
# ---------------------------------------------------------------------------
_FRAGE = re.compile(r"[^\n.!?]*\?\s*[^\w\n]*$")


def schlussfrage(post: dict) -> str:
    absaetze = [a.strip() for a in (post.get("text") or "").split("\n") if a.strip() and not a.strip().startswith("#")]
    for a in reversed(absaetze):
        if "?" in a:
            return a[: a.rfind("?") + 1].strip()
    return ""


def hauptzeichen(post: dict, reel_format: str | None = None) -> str | None:
    zweites = post.get("_reel_nr") == 2 or (post.get("meta") or {}).get("reel_nr") == 2
    if zweites and reel_format in FESTER_HOOK:
        return None
    z = zeichen_in(_hook(post))
    return z[0] if len(z) == 1 else None          # Drei-Zeichen-Hooks haben kein einzelnes Hauptzeichen


def _inhalt(post: dict) -> set[str]:
    sk = post.get("skript") or {}
    return _woerter(" ".join([post.get("text") or ""] + _zeilen(post) + [sk.get("hook") or ""]))


def tages_befunde(posts: list[dict], sprache: str, reel_format: str | None = None) -> dict[int, list[str]]:
    out: dict[int, list[str]] = {}
    if sprache == "hu":
        for i, b in hagyomany.tages_befunde([p for p in posts]).items():
            out.setdefault(i, []).extend(b)
    fragen: dict[str, int] = {}
    zeichen: dict[str, int] = {}
    for i, p in enumerate(posts):
        if p.get("art") not in ("post", "reel"):
            continue
        f = schlussfrage(p).lower()
        if f and f in fragen:
            out.setdefault(i, []).append(f"{FORMAT}: dieselbe Schlussfrage wie in einem anderen Eintrag heute – eine neue")
        fragen.setdefault(f, i)
        if sprache == "hu":
            h = hauptzeichen(p, reel_format)
            if h and h in zeichen:
                out.setdefault(i, []).append(f"{FORMAT}: {h} ist heute schon Hauptzeichen eines anderen Eintrags – "
                                             "ein anderes Zeichen")
            if h:
                zeichen.setdefault(h, i)
        for j in range(i):
            q = posts[j]
            if q.get("art") not in ("post", "reel"):
                continue
            a, b = _inhalt(p), _inhalt(q)
            if a and b and len(a & b) / min(len(a), len(b)) > 0.6:
                out.setdefault(i, []).append(f"{FORMAT}: mehr als 60 % gleiche Wörter wie ein anderer Eintrag heute – "
                                             "anderer Inhalt")
                break
    return out
