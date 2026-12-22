"""
Automatisch posten (Facebook-Seite, Instagram, TikTok, LinkedIn)

Ablauf jede Minute, wenn der Hauptschalter an ist:
1. Planen: Posts von heute und morgen in der Posting-Sprache bekommen pro Plattform
   einen Termin (Story, Feed-Post, Reel und zweites Reel zu festen Uhrzeiten, Wiener Zeit).
2. Faellige Termine ausfuehren: Bild/Video erzeugen, posten, Ergebnis merken.
   Fehler werden bis zu 3x wiederholt (alle 15 Minuten), danach bleibt der Fehler stehen.

Freigabe:
- "auto": geht raus, ausser du setzt den Post auf "Nicht posten" (gestoppt)
- "freigabe": geht nur raus, wenn der Post "Freigegeben" ist
Nach mehr als 12 Stunden Verspaetung wird ein Termin nicht mehr nachgeholt.
"""

from __future__ import annotations

import os
import re
import unicodedata
import threading
import time
from datetime import date, datetime, timedelta, timezone

import db
import himmel
import linkedin
import meta
import paket
import redaktion
import pinterest
import tiktok
from claude import frage_json
from wirkung import link_basis

ZEICHEN_KURZ = ["ari", "tau", "gem", "can", "leo", "vir", "lib", "sco", "sag", "cap", "aqu", "pis"]


def post_link(post: dict) -> str:
    """Klickbarer Post-Link zur Landingpage: q=p<id> (Wirkung), lang= (Sprache), bei Posts zu einem Sternzeichen
    z=<Zeichen> -- die Landingpage oeffnet dann gleich dessen Tageshoroskop, sonst den Gratis-Test."""
    import medien
    sprache = (post.get("sprache") or "en")[:2]
    link = f"{link_basis()}?q=p{post['id']}&lang={sprache}"
    try:
        idx = medien.stil(post).get("zeichen")
        if idx is None:
            idx = medien.zeichen_aus_text(post.get("titel"))
    except Exception:
        idx = None
    if isinstance(idx, int) and 0 <= idx < 12:
        link += f"&z={ZEICHEN_KURZ[idx]}"
    return link


STANDARD = {"an": False, "sprache": "en", "sprache_pl": {}, "modus": "auto", "tiktok_modus": "entwurf",
            "zeiten": {"story": "09:00", "post": "12:30", "reel": "19:00", "reel2": "19:30"},
            "plattformen": {"facebook": True, "instagram": True, "tiktok": False, "linkedin": False, "pinterest": False},
            # Plaetze, die Attila je Plattform selbst hochlaedt (z. B. {"facebook": ["reel", "reel2"]}) -- gehen nicht automatisch raus
            "selbst": {}}
SELBST_TEXT = "Lädst du selbst hoch – geht nicht automatisch raus."
PLATTFORMEN = ("facebook", "instagram", "tiktok", "linkedin", "pinterest")
# Pinterest: Feed-Post (Titelbild), Story (Hochformat) und die Reels (Video-Pins) -- seit 07.11. auch Videos
NUR_BILDER = {"pinterest"}
# TikTok nimmt nur Videos: dort gehen nur die Reels hin
NUR_REELS = {"tiktok"}
# Storys gibt es auf LinkedIn nicht
OHNE_STORYS = {"linkedin"}
# Auf dem persoenlichen LinkedIn-Profil waeren zwei Reels am Tag zu viel: automatisch nur das erste
# das zweite Reel des Tages geht auf TikTok, Facebook und Instagram (nur LinkedIn bekommt eins)
NUR_ERSTES_REEL = {"linkedin"}
REEL2_NUR = "Zweites Reel geht nicht auf LinkedIn."


def platz(post: dict) -> str:
    """Termin-Platz eines Posts: story, post, reel oder reel2 (= zweites Reel des Tages, eigene Uhrzeit)."""
    art = post.get("art") or "post"
    if art == "reel" and (post.get("meta") or {}).get("reel_nr") == 2:
        return "reel2"
    return art


def passt(plattform: str, art: str) -> bool:
    """Geht diese Art von Post auf diese Plattform?"""
    if plattform in NUR_REELS:
        return art == "reel"
    if plattform in NUR_BILDER:
        return art in ("post", "story", "reel")
    if plattform in OHNE_STORYS:
        return art != "story"
    return True
# "alle": jeder der drei Posts eines Tages in einer anderen Sprache, die Reihenfolge rotiert taeglich --
# so kommt jede Sprache gleich oft dran (in 4 Tagen je dreimal) und jede Art in jeder Sprache.
# Das zweite Reel ("reel2") bekommt die vierte Sprache des Tages -- so kommt jeden Tag jede Sprache einmal dran,
# und Story/Feed-Post/Reel behalten ihre bisherige Rotation.
ROTATION = ("en", "de", "hu", "it")
ARTEN = ("story", "post", "reel", "reel2")


SPRACHEN_POSTEN = ("de", "en", "hu", "it")


def sprache_fuer(tag: date, art: str, e: dict, plattform: str | None = None) -> str:
    """art: Termin-Platz (story, post, reel, reel2). Das Dashboard rechnet das in spracheFuer() nach.
    Eine Plattform kann eine eigene Sprache haben (z. B. Facebook Ungarisch, Instagram Englisch)."""
    eigen = (e.get("sprache_pl") or {}).get(plattform) if plattform else None
    if eigen in SPRACHEN_POSTEN:
        return eigen
    if e.get("sprache") != "alle":
        return e["sprache"]
    return ROTATION[(tag.toordinal() * 3 + ARTEN.index(art if art in ARTEN else "post")) % len(ROTATION)]


def benoetigte_sprachen(e: dict, tage: list[date]) -> list[str]:
    """Welche Sprachen der Tagesplan an diesen Tagen fuers Posten liefern muss (auch eigene Sprachen eingeschalteter Plattformen)."""
    eigene = {s for p, s in (e.get("sprache_pl") or {}).items() if s in SPRACHEN_POSTEN and (e.get("plattformen") or {}).get(p)}
    if e.get("sprache") != "alle":
        return sorted({e["sprache"]} | eigene, key=ROTATION.index)
    return sorted({sprache_fuer(t, a, e) for t in tage for a in ARTEN} | eigene, key=ROTATION.index)


def aktive_sprachen(e: dict, tage: list[date]) -> list[str]:
    """Benoetigte Sprachen, die im Tagesplan auch angehakt sind. Abgewaehlt = wird nicht erstellt und nicht gepostet
    (22.12.: eine Plattform auf Englisch schaltete die abgewaehlte Sprache vorher immer wieder ein)."""
    import tagesplan
    an = tagesplan.sprachen()
    return [s for s in benoetigte_sprachen(e, tage) if s in an]


MAX_VERSUCHE = 3
_SPERRE = threading.Lock()


def einstellungen() -> dict:
    try:
        gespeichert = db.lade_einstellung("posten", {}) or {}
    except Exception:
        gespeichert = {}
    e = {**STANDARD, **{k: v for k, v in gespeichert.items() if k in STANDARD}}
    e["zeiten"] = {**STANDARD["zeiten"], **(gespeichert.get("zeiten") or {})}
    e["plattformen"] = {**STANDARD["plattformen"], **(gespeichert.get("plattformen") or {})}
    e["sprache_pl"] = {p: s for p, s in (gespeichert.get("sprache_pl") or {}).items() if p in PLATTFORMEN and s in SPRACHEN_POSTEN}
    e["selbst"] = _selbst_sauber(gespeichert.get("selbst"))
    return e


def _selbst_sauber(roh) -> dict:
    if not isinstance(roh, dict):
        return {}
    return {p: [a for a in ARTEN if a in (liste or [])] for p, liste in roh.items()
            if p in PLATTFORMEN and isinstance(liste, list) and any(a in ARTEN for a in liste)}


def selbst(e: dict, plattform: str, platz_: str) -> bool:
    """Laedt Attila diesen Platz auf dieser Plattform selbst hoch?"""
    return platz_ in (e.get("selbst") or {}).get(plattform, [])


def selbst_anwenden(e: dict, jetzt: datetime | None = None) -> int:
    """Schon geplante Termine fuer Plaetze, die Attila jetzt selbst hochlaedt, fallen weg (die anderen bleiben)."""
    jetzt = jetzt or datetime.now(himmel.WIEN)
    weg = 0
    for z in db.lade_geplante_termine(jetzt - timedelta(days=2)):
        if selbst(e, z["plattform"], platz({"art": z["art"], "meta": z.get("meta") or {}})):
            db.setze_veroeffentlichung(z["id"], "abgebrochen", fehler=SELBST_TEXT)
            weg += 1
    return weg


def speichere_einstellungen(neu: dict) -> dict:
    e = einstellungen()
    if "an" in neu:
        e["an"] = bool(neu["an"])
    if neu.get("sprache") in ("de", "en", "hu", "it", "alle"):
        e["sprache"] = neu["sprache"]
    if isinstance(neu.get("sprache_pl"), dict):        # "" = wie die allgemeine Sprache
        for p, sp in neu["sprache_pl"].items():
            if p not in PLATTFORMEN:
                continue
            if sp in SPRACHEN_POSTEN:
                e["sprache_pl"][p] = sp
            else:
                e["sprache_pl"].pop(p, None)
    if neu.get("modus") in ("auto", "freigabe"):
        e["modus"] = neu["modus"]
    if neu.get("tiktok_modus") in ("entwurf", "direkt"):
        e["tiktok_modus"] = neu["tiktok_modus"]
    for art, zeit in (neu.get("zeiten") or {}).items():
        if art in STANDARD["zeiten"]:
            datetime.strptime(zeit, "%H:%M")       # wirft bei falscher Uhrzeit
            e["zeiten"][art] = zeit
    for p, an in (neu.get("plattformen") or {}).items():
        if p in PLATTFORMEN:
            e["plattformen"][p] = bool(an)
    if "selbst" in neu:
        e["selbst"] = _selbst_sauber(neu["selbst"])
    db.setze_einstellung("posten", e)
    if "selbst" in neu:
        try:
            selbst_anwenden(e)
        except Exception as ex:  # noqa: BLE001
            print(f"[Posten] Selbst hochladen anwenden: {ex}", flush=True)
    if isinstance(neu.get("sprache_pl"), dict) or neu.get("sprache"):
        try:
            sprache_anwenden(e)
        except Exception as ex:  # noqa: BLE001 -- beim Posten wird die Sprache ohnehin noch einmal geprueft
            print(f"[Posten] Termine nicht an die Sprache angepasst: {ex}", flush=True)
    if neu.get("zeiten"):
        try:
            zeiten_anwenden(e["zeiten"])
        except Exception as ex:  # noqa: BLE001 -- neue Termine bekommen die Zeiten ohnehin
            print(f"[Posten] Geplante Termine nicht verschoben: {ex}", flush=True)
    return e


def sprache_passt(post: dict, plattform: str, e: dict) -> bool:
    """Gehoert dieser Post (Sprache) nach den jetzigen Einstellungen auf diese Plattform?"""
    tag = post.get("geplant_fuer")
    if not tag:
        return True
    return post.get("sprache") == sprache_fuer(tag, platz(post), e, plattform)


def sprache_anwenden(e: dict, jetzt: datetime | None = None) -> int:
    """Nach einer Sprach-Umstellung: schon geplante Termine in der falschen Sprache fallen weg, die richtigen entstehen neu."""
    jetzt = jetzt or datetime.now(himmel.WIEN)
    weg = 0
    for z in db.lade_geplante_termine(jetzt - timedelta(days=2)):       # auch schon faellige, noch nicht gepostete
        if not sprache_passt({"art": z["art"], "meta": z.get("meta") or {}, "sprache": z.get("sprache"),
                              "geplant_fuer": z.get("geplant_fuer")}, z["plattform"], e):
            db.setze_veroeffentlichung(z["id"], "abgebrochen", fehler="Sprache der Plattform geändert – geht nicht raus.")
            weg += 1
    planen(e, jetzt)
    return weg


def termin_stoppen(zid: int, stopp: bool = True) -> dict:
    """Einen einzelnen Termin (ein Post auf EINER Plattform) stoppen oder wieder einplanen."""
    with db._verbindung() as conn, conn.cursor() as cur:
        cur.execute("select status from soraya_veroeffentlichungen where id = %s;", (zid,))
        z = cur.fetchone()
    if not z:
        raise KeyError(zid)
    if stopp:
        if z["status"] not in ("geplant", "fehler"):
            raise ValueError("Dieser Termin ist schon gepostet oder läuft gerade.")
        db.setze_veroeffentlichung(zid, "abgebrochen", fehler="Von dir gestoppt (nur diese Plattform).")
    else:
        if z["status"] != "abgebrochen":
            raise ValueError("Dieser Termin ist nicht gestoppt.")
        db.setze_veroeffentlichung(zid, "geplant")
    return {"id": zid, "status": "abgebrochen" if stopp else "geplant"}


def zeiten_anwenden(zeiten: dict, jetzt: datetime | None = None) -> int:
    """Noch nicht gepostete Termine (Zukunft) auf die neuen Uhrzeiten legen -- gleicher Tag, neue Zeit.
    Laege die neue Zeit heute schon in der Vergangenheit, bleibt der Termin, wie er ist."""
    jetzt = jetzt or datetime.now(himmel.WIEN)
    n = 0
    for z in db.lade_geplante_termine(jetzt):
        platz_ = platz({"art": z["art"], "meta": z.get("meta") or {}})
        zeit = zeiten.get(platz_)
        if not zeit:
            continue
        neu = termin(z["geplant_um"].astimezone(himmel.WIEN).date(), zeit)
        if neu > jetzt and neu != z["geplant_um"]:
            db.verschiebe_termin(z["id"], neu)
            n += 1
    return n


# Wunsch von Attila (26.10.): Story und erstes Reel 05:00, Feed-Post 12:00, zweites Reel 21:00 -- einmalig setzen
WUNSCH_ZEITEN = {"story": "05:00", "reel": "05:00", "post": "12:00", "reel2": "21:00"}


def wunsch_zeiten_einmal() -> bool:
    if db.lade_einstellung("zeiten_wunsch_2610", None):
        return False
    speichere_einstellungen({"zeiten": WUNSCH_ZEITEN})
    db.setze_einstellung("zeiten_wunsch_2610", {"gesetzt": datetime.now(himmel.WIEN).isoformat(timespec="minutes")})
    return True


def termin(tag: date, zeit: str) -> datetime:
    h, m = (int(x) for x in zeit.split(":"))
    return datetime(tag.year, tag.month, tag.day, h, m, tzinfo=himmel.WIEN)


def verbindungen() -> dict:
    """Facebook, Instagram, TikTok und LinkedIn zusammen (fuers Dashboard und den Zeitplan)."""
    return {**meta.verbindungen(), "tiktok": tiktok.verbindung(), "linkedin": linkedin.verbindung(),
            "pinterest": pinterest.verbindung()}


def _aktive_plattformen(e: dict) -> list[str]:
    v = verbindungen()
    return [p for p in PLATTFORMEN if e["plattformen"].get(p) and v[p]["verbunden"]]


def planen(e: dict | None = None, jetzt: datetime | None = None) -> int:
    """Termine fuer heute und morgen anlegen (bestehende bleiben, wie sie sind)."""
    e = e or einstellungen()
    jetzt = jetzt or datetime.now(himmel.WIEN)
    heute = jetzt.astimezone(himmel.WIEN).date()
    neu = 0
    plattformen = _aktive_plattformen(e)
    tage = [heute, heute + timedelta(days=1)]
    for post in db.lade_posts_zeitraum(heute, heute + timedelta(days=1), sprachen=aktive_sprachen(e, tage) or ["-"]):
        wo = platz(post)
        zeit = e["zeiten"].get(wo)
        if not zeit or post.get("status") == "gestoppt" or post.get("quelle") == "abo":   # Abo-Beitraege nie automatisch
            continue
        for p in plattformen:
            if post.get("sprache") != sprache_fuer(post["geplant_fuer"], wo, e, p):
                continue
            if not passt(p, post.get("art") or "post") or (wo == "reel2" and p in NUR_ERSTES_REEL):
                continue
            if selbst(e, p, wo):                          # laedt Attila selbst hoch
                continue
            if db.platz_belegt(post["id"], p):          # dieser Platz ist dort heute schon vergeben
                continue
            neu += db.plane_veroeffentlichung(post["id"], p, termin(post["geplant_fuer"], zeit))
    return neu


# Auf Facebook gibt es keine Bio. Links im Text kosten dort Reichweite (Facebook-Tipp) -- deshalb kein Link im Text,
# sondern ein Hinweis auf den Link oben auf der Seite (Website der Seite, am besten mit ?q=bio-fb)
BIO_ERSATZ = [(r"link in (the )?bio", "link at the top of our page"), (r"Link in (der )?Bio", "Link oben auf unserer Seite"),
              (r"link a bióban", "link az oldalunk tetején"), (r"link nella bio|link in bio", "link in cima alla nostra pagina")]


# LinkedIn: dort steht der echte Link unter dem Text
BIO_UNTEN = [(r"link in (the )?bio", "link below"), (r"Link in (der )?Bio", "Link unten"),
             (r"link a bióban", "link lent"), (r"link nella bio|link in bio", "link qui sotto")]


def _ohne_bio(text: str, sprache: str, ersatz_liste: list | None = None) -> str:
    liste = ersatz_liste or BIO_ERSATZ
    regeln = {"en": liste[:1], "de": liste[1:2], "hu": liste[2:3], "it": liste[3:]}.get(sprache, [])
    for muster, ersatz in regeln:
        text = re.sub(muster, lambda m: ersatz[0].upper() + ersatz[1:] if m.group(0)[0].isupper() else ersatz,
                      text, flags=re.IGNORECASE)
    return text


HASHTAGS_MAX = 5
HOOK_MAX = 125           # so viel zeigt Instagram vor "… mehr"
ABSATZ_MAX = 160          # laengere Absaetze werden an Satzgrenzen geteilt (sehr kurz, gut lesbar am Handy)
_ABK = re.compile(r"\b(z\. ?B\.|d\. ?h\.|u\. ?a\.|bzw\.|ca\.|Nr\.|vs\.|e\. ?g\.|i\. ?e\.|pl\.|kb\.|ill\.|ecc\.)", re.IGNORECASE)
_SATZ = re.compile(r"(?<=[.!?…])\s+(?=[^\s])|(?<=[\U0001F300-\U0001FAFF☀-➿])\s+(?=[A-ZÄÖÜÁÉÍÓŐÚŰ])")
_BIO = re.compile(r"\bbio\b|bióban", re.IGNORECASE)


def _saetze(absatz: str) -> list[str]:
    geschuetzt = _ABK.sub(lambda m: m.group(0).replace(".", "\x00"), absatz)
    return [s.replace("\x00", ".").strip() for s in _SATZ.split(geschuetzt) if s.strip()]


def _teile_absatz(absatz: str) -> list[str]:
    """Zu langen Absatz in Stuecke von hoechstens ABSATZ_MAX Zeichen teilen (nur an Satzgrenzen)."""
    if len(absatz) <= ABSATZ_MAX:
        return [absatz]
    stuecke, akt = [], ""
    for s in _saetze(absatz):
        if akt and len(akt) + 1 + len(s) > ABSATZ_MAX:
            stuecke.append(akt)
            akt = s
        else:
            akt = f"{akt} {s}".strip()
    return stuecke + ([akt] if akt else [])


def _luftig(text: str) -> str:
    """Bildunterschrift wie von einer Social-Media-Redaktion gesetzt:
    - Hook allein in der ersten Zeile (steht er mit weiteren Saetzen in einem Absatz, wird er abgetrennt,
      sofern er in die ersten 125 Zeichen passt -- mehr zeigt Instagram nicht vor "… mehr"),
    - kurze Absaetze (lange werden an Satzgrenzen geteilt), genau eine Leerzeile dazwischen,
    - die Handlungsaufforderung mit "Link in Bio" als eigener letzter Absatz."""
    text = re.sub(r"[ \t]+\n", "\n", text.replace("\r", "").strip())
    absaetze = [a.strip() for a in re.split(r"\n\s*\n", text) if a.strip()]
    if not absaetze:
        return ""
    # Zeilen innerhalb des ersten Absatzes: die erste Zeile ist der Hook
    erste = absaetze[0].split("\n")
    if len(erste) > 1:
        absaetze[0:1] = [erste[0].strip(), "\n".join(erste[1:]).strip()]
    else:
        s = _saetze(absaetze[0])
        if len(s) > 1 and len(s[0]) <= HOOK_MAX:
            absaetze[0:1] = [s[0], " ".join(s[1:])]
    # Aufforderung mit Link in Bio ans Ende, als eigener Absatz
    letzter = absaetze[-1]
    if len(absaetze) > 1 or "\n" not in letzter:
        s = _saetze(letzter)
        i = next((k for k in range(len(s) - 1, -1, -1) if _BIO.search(s[k])), None)
        if i and len(s[i].split()) <= 4 and not s[i - 1].rstrip().endswith("?"):
            i -= 1                                   # "… gratis, ohne Konto. Link in Bio ✨" bleibt zusammen
        if i:
            absaetze[-1:] = [" ".join(s[:i]), " ".join(s[i:])]
    # die Frage zum Kommentieren ("Welches Zeichen bist du? Schreib es in die Kommentare 👇") steht allein
    k = len(absaetze) - (2 if len(absaetze) > 1 and _BIO.search(absaetze[-1]) else 1)
    if k >= 1 and "\n" not in absaetze[k]:
        s = _saetze(absaetze[k])
        j = next((x for x in range(len(s) - 1, max(-1, len(s) - 3), -1) if s[x].rstrip().endswith("?")), None)
        if j:
            absaetze[k:k + 1] = [" ".join(s[:j]), " ".join(s[j:])]
    aus = []
    for a in absaetze:
        aus += [a] if "\n" in a else _teile_absatz(a)
    return "\n\n".join(aus)


# Auf Instagram sind Links im Text nicht klickbar: der Weg zur App geht ueber das Profil (Link in Bio)
IG_HINWEIS = {"de": "🔗 Dein Horoskop gratis: Link in Bio", "en": "🔗 Your free horoscope: link in bio",
              "hu": "🔗 Az ingyenes horoszkópod: link a bióban", "it": "🔗 Il tuo oroscopo gratis: link in bio"}


def _instagram_name() -> str | None:
    try:
        return (meta.zugang("instagram") or {}).get("name")
    except Exception:  # noqa: BLE001 -- ohne Namen geht der Hinweis auch
        return None


IG_SPEICHERN = {"de": "🔖 Speichern – für später", "en": "🔖 Save this for later", "hu": "🔖 Mentsd el későbbre",
                "it": "🔖 Salvalo per dopo"}


# Link-Hinweise ("Link in Bio", "Link oben auf unserer Seite", @Profil) im Beitragstext: Attila moechte sie weder
# auf Instagram noch auf Facebook (Plattformen zeigen solche Beitraege weniger Leuten). Der Link steht im Profil.
_LINK_HINWEIS = re.compile(r"\bbio\b|bióban|link (oben|at the top|az oldalunk|in cima)|🔗", re.IGNORECASE)


def _ohne_link_hinweis(text: str) -> str:
    """Kurze Absaetze mit Link-Hinweis entfernen (der Hook bleibt immer)."""
    absaetze = text.split("\n\n")
    behalten = [a for i, a in enumerate(absaetze) if i == 0 or len(a) > 140 or not _LINK_HINWEIS.search(a)]
    return "\n\n".join(behalten)


def _mit_bio_hinweis(text: str, sprache: str, speichern: bool = False) -> str:
    """Instagram: ohne Link-Hinweis im Text (auf Wunsch); speichern: Bitte ums Speichern (staerkstes Signal)."""
    zeilen = [IG_SPEICHERN.get(sprache, IG_SPEICHERN["en"])] if speichern else []
    text = _ohne_link_hinweis(text)
    return f"{text}\n\n" + "\n".join(zeilen) if zeilen else text


# ---------------------------------------------------------------------------
# LinkedIn: dein persoenliches Profil -- sachlicher Ton, klickbarer Link, hoechstens 3 Hashtags
# ---------------------------------------------------------------------------
LI_LINK = {"de": "Dein persönliches Horoskop, kostenlos", "en": "Your personal horoscope, free",
           "hu": "A személyes horoszkópod, ingyen", "it": "Il tuo oroscopo personale, gratis"}
_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200D]")
_SPRACHE_NAME = {"de": "Deutsch", "en": "Englisch", "hu": "Ungarisch", "it": "Italienisch"}
LI_SCHEMA = {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"],
             "additionalProperties": False}
LI_SYSTEM = ("Du bist Redakteurin für das persönliche LinkedIn-Profil des Gründers der Astrologie-App Soraya. "
             "Du schreibst Social-Media-Texte für LinkedIn um: ruhig, sachlich, professionell, nahbar – "
             "wie ein kurzer Gedanke eines Gründers, nicht wie Werbung.")


def _li_regelbasiert(text: str, sprache: str) -> str:
    """Ohne KI: Emojis und "Link in Bio" raus, Absaetze bleiben."""
    text = _EMOJI.sub("", _ohne_bio(text, sprache, BIO_UNTEN))
    zeilen = [z for z in text.split("\n") if not _BIO.search(z)]
    text = re.sub(r"[ \t]+", " ", "\n".join(zeilen))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(z.strip() for z in text.split("\n"))).strip()


def linkedin_text(post: dict) -> str:
    """Sachliche Fassung des Post-Textes fuer LinkedIn (einmal erzeugt, im Post gemerkt -- Wiederholungen
    kosten nichts). Railway-Variable LINKEDIN_KI=0: ohne KI, nur aufgeraeumt."""
    gemerkt = (post.get("meta") or {}).get("linkedin_text")
    if gemerkt:
        return gemerkt
    sprache = post.get("sprache") or "en"
    roh = _luftig(post.get("text") or "")
    text = ""
    if (os.environ.get("LINKEDIN_KI") or "1").strip() != "0" and roh:
        try:
            text = (frage_json(LI_SYSTEM, (
                f"Schreib diesen Text für LinkedIn um. Sprache: {_SPRACHE_NAME.get(sprache, 'Englisch')} (dieselbe "
                "wie das Original, muttersprachlich). Gleicher Inhalt und Anlass, aber sachlicher, professioneller Ton; "
                "erste Zeile ein klarer Gedanke (kein Clickbait); kurze Absätze mit Leerzeile; höchstens ein Emoji; "
                "keine Hashtags, keine Links, kein „Link in Bio“, keine Heils- oder Glücksversprechen; "
                "400 bis 1000 Zeichen.\n\nOriginal:\n" + roh), LI_SCHEMA, effort="low", max_tokens=1500)
                    .get("text") or "").strip()
        except Exception as ex:  # noqa: BLE001 -- dann eben die aufgeraeumte Fassung
            print(f"[LinkedIn] Umschreiben ging nicht: {ex}", flush=True)
            text = ""
        if text and (len(text) < 120 or "http" in text or _BIO.search(text)):
            text = ""           # unbrauchbar -> aufgeraeumte Fassung
    text = text or _li_regelbasiert(roh, sprache)
    try:
        db.setze_meta(post["id"], "linkedin_text", text)
    except Exception:  # noqa: BLE001
        pass
    return text


TIKTOK_TEXT_MAX = 420
# Grund zum Folgen (auf TikTok schauen viele das Video, gehen aber nicht aufs Profil)
TIKTOK_FOLGEN = {"de": "Folge Soraya für deinen täglichen Mond 🌙", "en": "Follow for your daily moon 🌙",
                 "hu": "Kövess, és minden nap megtudod, mit üzen a Hold 🌙", "it": "Segui per la tua luna di ogni giorno 🌙"}


TIKTOK_SUCHE = {"de": "Horoskop & Astrologie für jeden Tag", "en": "Daily horoscope & astrology",
                "hu": "Napi horoszkóp és asztrológia", "it": "Oroscopo e astrologia ogni giorno"}


def tiktok_text(post: dict) -> str:
    """Beschreibung fuer TikTok: Reel-Titel vorn (damit Soraya das Video spaeter zuordnet), kurzer Text mit
    einer Kommentar-Frage, 5 Hashtags. Bei Entwuerfen setzt TikTok keinen Text -- Attila kopiert ihn im Studio."""
    sprache = post.get("sprache") or "en"
    titel = (post.get("titel") or "").strip()
    text = redaktion.mit_kommentar_frage(post.get("text") or "", sprache, f"p{post.get('id')}", 0, ein_zeichen(post) is not None)
    # "Link in Bio" ist auf TikTok (unter 1000 Followern) nicht antippbar -> stattdessen die kurze Adresse zum Lesen
    absaetze = [a.strip() for a in _luftig(text).split("\n\n") if a.strip() and not _BIO.search(a)]
    # TikTok ist auch eine Suche: eine kurze Zeile mit den Suchwoertern (Sternzeichen, Horoskop)
    idx = _zeichen_im(post)
    such = TIKTOK_SUCHE.get(sprache[:2], TIKTOK_SUCHE["en"])
    if idx is not None:
        name = paket.medien.ZEICHEN_NAMEN[idx][_SPRACH_SPALTE.get(sprache[:2], 1)]
        such = PIN_SEO_ZEICHEN.get(sprache[:2], PIN_SEO_ZEICHEN["en"]).format(z=name[:1].upper() + name[1:]).rstrip(".") + " · " + such
    rumpf = "\n\n".join(absaetze)
    # Reel-Titel vorn, damit Soraya selbst hochgeladene Videos zuordnet (wenn der Hook nicht schon damit beginnt)
    if titel and not (absaetze and absaetze[0].lower().startswith(titel.lower()[:30])):
        rumpf = titel + "\n" + rumpf                # gleicher Absatz wie der Hook -> beide bleiben in der Kurzfassung
    return mit_tags(rumpf, [such, TIKTOK_FOLGEN.get(sprache, TIKTOK_FOLGEN["en"])], seo_tags(post, "tiktok"))


def tiktok_texte(tage: int = 3) -> list[dict]:
    """Reels, die an TikTok gingen (neueste zuerst), mit dem fertigen Text zum Kopieren."""
    seit = datetime.now(himmel.WIEN) - timedelta(days=tage)
    out = []
    for z in db.lade_gemerkte_zahlen("tiktok", seit, limit=12):
        post = db.lade_post(z["post_id"])
        if post:
            out.append({"post_id": post["id"], "titel": post.get("titel"), "sprache": post.get("sprache"),
                        "gepostet": z.get("gepostet"), "zuordnet": z.get("zahlen_am") is not None,
                        "text": tiktok_text(post)})
    return out


# Pinterest ist eine Suchmaschine: ein Stichwort im Titel hilft, gefunden zu werden
PIN_STICHWORT = {"de": "Horoskop & Astrologie", "en": "Horoscope & Astrology", "hu": "Horoszkóp és asztrológia",
                 "it": "Oroscopo e astrologia"}
PIN_AUFRUF = {"de": "✨ Dein persönliches Horoskop gratis – tippe auf den Pin.",
              "en": "✨ Your personal horoscope, free – tap the Pin.",
              "hu": "✨ Személyes horoszkópod ingyen – koppints a pinre.",
              "it": "✨ Il tuo oroscopo personale gratis – tocca il Pin."}


def pin_titel(post: dict) -> str:
    sprache = (post.get("sprache") or "en")[:2]
    titel = (post.get("titel") or "Soraya").strip()
    stichwort = PIN_STICHWORT.get(sprache, PIN_STICHWORT["en"])
    erstes = stichwort.split()[0].lower()
    if erstes not in titel.lower() and len(titel) + 3 + len(stichwort) <= 100:
        titel = f"{titel} – {stichwort}"
    return titel[:100]


# Pinterest ist eine Suchmaschine: Beschreibung mit den Woertern, nach denen gesucht wird, und mehr Hashtags
PIN_SEO = {"de": "Tageshoroskop, Mondphasen und Sternzeichen erklärt – Astrologie, persönlich gedeutet.",
           "en": "Daily horoscope, moon phases and zodiac sign meanings – astrology made personal.",
           "hu": "Napi horoszkóp, holdfázisok és a csillagjegyek jelentése – személyre szabott asztrológia.",
           "it": "Oroscopo del giorno, fasi lunari e significato dei segni zodiacali – astrologia su misura."}
PIN_SEO_ZEICHEN = {"de": "{z} Horoskop heute.", "en": "{z} horoscope today.", "hu": "{z} napi horoszkóp.",
                   "it": "Oroscopo {z} di oggi."}
PIN_TAGS = {"de": "#horoskop #astrologie #sternzeichen #tageshoroskop #mondphasen #geburtshoroskop #spiritualität",
            "en": "#horoscope #astrology #zodiacsigns #dailyhoroscope #moonphases #birthchart #spirituality",
            "hu": "#horoszkóp #asztrológia #csillagjegyek #napihoroszkóp #holdfázisok #születésihoroszkóp #spiritualitás",
            "it": "#oroscopo #astrologia #segnizodiacali #oroscopodioggi #fasilunari #temanatale #spiritualità"}
PIN_TAGS_MAX = 10
_SPRACH_SPALTE = {"de": 0, "en": 1, "hu": 2, "it": 3}


HASHTAGS_JE_PLATTFORM = {"instagram": 5, "facebook": 5, "tiktok": 8, "pinterest": PIN_TAGS_MAX, "linkedin": 3}


def _tag_schluessel(t: str) -> str:
    """#Asztrológia und #asztrologia sind derselbe Hashtag (Gross/klein, Akzente)."""
    roh = unicodedata.normalize("NFKD", t.lstrip("#").lower())
    return "".join(c for c in roh if not unicodedata.combining(c))


def _zeichen_tag_passt(tag: str, post: dict) -> bool:
    """Ein Sternzeichen-Hashtag (#vizonto, #ikrek ...) nur, wenn der Post dieses Zeichen auch nennt."""
    import tagesplan
    im_tag = tagesplan.zeichen_im_text(tag.lstrip("#"))
    if not im_tag:
        return True
    sk = post.get("skript") or {}
    genannt = tagesplan.zeichen_im_text(" ".join([post.get("titel") or "", post.get("text") or "", sk.get("hook") or ""]))
    return bool(im_tag & genannt)


def seo_tags(post: dict, plattform: str) -> list[str]:
    """Hashtags je Plattform: zuerst die vom Tagesplan (Thema), dann das Sternzeichen des Posts und die grossen
    Such-Hashtags der Sprache (#astrology, #horoscope ...) -- ohne Doppelte, so viele, wie die Plattform mag."""
    sprache = (post.get("sprache") or "en")[:2]
    # alle Sternzeichen, die der Hook / die Ueberschrift nennt (Drei-Zeichen-Check: alle drei), sonst das eine
    import tagesplan
    sk = post.get("skript") or {}
    vorn = " ".join([post.get("titel") or "", sk.get("hook") or "", (post.get("text") or "").split("\n", 1)[0]])
    alle = sorted(tagesplan.zeichen_im_text(vorn))[:3]
    idx = _zeichen_im(post)
    if idx is not None and idx not in alle:
        alle = [idx] + alle[:2]
    zeichen = ["#" + paket.medien.ZEICHEN_NAMEN[i][_SPRACH_SPALTE.get(sprache, 1)].replace(" ", "") for i in alle]
    eigene = [t for t in (post.get("hashtags") or "").split()[:5] if _zeichen_tag_passt(t, post)]
    gross = PIN_TAGS.get(sprache, PIN_TAGS["en"]).split()
    n = HASHTAGS_JE_PLATTFORM.get(plattform, HASHTAGS_MAX)
    reihe = zeichen + eigene[:max(1, n - len(zeichen) - 1)] + gross[:1] + eigene + gross[1:]
    tags, gesehen = [], set()
    for t in reihe:
        k = _tag_schluessel(t)
        if k and k not in gesehen and re.fullmatch(r"#?\w+", t):
            gesehen.add(k)
            tags.append("#" + t.lstrip("#"))
    return marke_und_filter(tags, post)[:n] if plattform != "pinterest" else tags[:n]


MARKE = "#soraya"
_FREMD_TAG = re.compile(r"tiktok|fyp|foryou|reels?\b|instagram|insta", re.IGNORECASE)
_MOND_TAG = re.compile(r"holdf[aá]zis|mondphase|moonphase|fasilunar", re.IGNORECASE)
_MOND_THEMA = re.compile(r"új ?hold|telihold|holdfázis|neumond|vollmond|mondphase|new moon|full moon|moon phase|"
                         r"luna nuova|luna piena|fase lunare", re.IGNORECASE)


def marke_und_filter(tags: list[str], post: dict) -> list[str]:
    """Auftrag Attila 09.12.: #soraya immer dabei (an zweiter Stelle), keine Plattform-fremden Tags (#tiktok…),
    der Mondphasen-Tag nur, wenn es wirklich um eine Mondphase geht."""
    sk = post.get("skript") or {}
    mond = _MOND_THEMA.search(" ".join([post.get("titel") or "", post.get("text") or "", sk.get("hook") or "",
                                        str((post.get("meta") or {}).get("thema") or "")]))
    rein = [t for t in tags if not _FREMD_TAG.search(t) and (mond or not _MOND_TAG.search(t)) and t.lower() != MARKE]
    return rein[:1] + [MARKE] + rein[1:]


def _zeichen_im(post: dict) -> int | None:
    """Sternzeichen, um das es im Post geht (Bild-Stil, Anfang des Titels oder ein Zeichen-Name im Titel)."""
    idx = paket.medien.stil(post).get("zeichen")
    if idx is None:
        idx = paket.medien.zeichen_aus_text(post.get("titel"))
    if idx is None:
        woerter = set(re.findall(r"\w+", (post.get("titel") or "").lower()))
        idx = next((i for i, namen in enumerate(paket.medien.ZEICHEN_NAMEN) if woerter & set(namen)), None)
    return idx


def ein_zeichen(post: dict) -> int | None:
    """Das eine Sternzeichen, um das es im Post geht -- None, wenn keins oder mehrere (z. B. Drei-Zeichen-Check)."""
    idx = paket.medien.stil(post).get("zeichen")
    if idx is not None:
        return idx
    woerter = set(re.findall(r"\w+", (post.get("titel") or "").lower()))
    treffer = [i for i, namen in enumerate(paket.medien.ZEICHEN_NAMEN) if woerter & {n.lower() for n in namen}]
    return treffer[0] if len(treffer) == 1 else None


def pinterest_text(post: dict) -> str:
    """Pin-Beschreibung (hoechstens 500 Zeichen): Pinterest ist eine Suche -- klare Saetze mit Stichworten statt
    Plaudern, ohne "Link in Bio" (der Pin selbst verlinkt) und ohne Kommentar-Frage, dann eine Zeile mit den
    Suchwoertern (Sternzeichen, Tageshoroskop, Mondphasen ...), die Aufforderung und bis zu 10 Hashtags."""
    sprache = (post.get("sprache") or "en")[:2]
    absaetze = [a.strip() for a in _luftig(post.get("text") or "").split("\n\n") if a.strip() and not _BIO.search(a)]
    if len(absaetze) > 1 and redaktion.hat_kommentar_frage(absaetze[-1]):
        absaetze = absaetze[:-1]
    if post.get("art") == "story":
        absaetze = [t for t in (paket.medien.ohne_antwort_anleitung(a) for a in absaetze) if t]
    idx = _zeichen_im(post)
    seo = PIN_SEO.get(sprache, PIN_SEO["en"])
    if idx is not None:
        name = paket.medien.ZEICHEN_NAMEN[idx][_SPRACH_SPALTE.get(sprache, 1)]
        seo = PIN_SEO_ZEICHEN.get(sprache, PIN_SEO_ZEICHEN["en"]).format(z=name[:1].upper() + name[1:]) + " " + seo
    aufruf = PIN_AUFRUF.get(sprache, PIN_AUFRUF["en"])
    tags = seo_tags(post, "pinterest")
    # hoechstens 200 Zeichen ohne Hashtags: erster Satz, dann (wenn es passt) Suchwoerter und die Aufforderung
    rumpf = kurz(absaetze[0] if absaetze else "", [seo, aufruf])
    return "\n\n".join([rumpf] + ([" ".join(tags)] if tags else []))[:500]


def pin_fassung(post: dict) -> dict:
    """Bild fuer den Pin: Story ohne Antwort-Knoepfe und ohne „Antworte mit …“ (auf Pinterest kann man nicht
    antworten); Feed-Post ohne „Wischen →“ (ein Pin ist nur das Titelbild) -- stattdessen der Knopf zum Horoskop."""
    if post.get("art") == "post":
        return {**post, "meta": {**(post.get("meta") or {}), "folien": []}}
    if post.get("art") != "story":
        return post
    meta = {**(post.get("meta") or {}), "bild_punkte": []}
    text = paket.medien.ohne_antwort_anleitung(post.get("text") or "")
    return {**post, "meta": meta, "text": text or post.get("text")}


# Facebook: aus Lesern werden Follower der Seite (die Seite hat noch kaum Follower)
FB_FOLGEN = {"de": "➕ Folge der Seite – jeden Tag dein Himmel", "en": "➕ Follow the page – your sky, every day",
             "hu": "➕ Kövesd az oldalt – minden nap új üzenet a csillagoktól", "it": "➕ Segui la pagina – il tuo cielo, ogni giorno"}


FB_MAX = 200


def kurz(text: str, extras: list[str] | None = None, max_zeichen: int = FB_MAX) -> str:
    """Beschreibung hoechstens max_zeichen (ohne Hashtags, Emojis zaehlen mit): erster Satz (Hook) und die Frage
    zum Kommentieren; Zusatzzeilen (z. B. „Folge der Seite“) nur, solange es passt. Wunsch Attila 09.11. nach dem
    Facebook-Tipp (100-200 Zeichen = mehr Aufrufe), fuer alle Plattformen."""
    absaetze = [a.strip() for a in (text or "").split("\n\n") if a.strip()]
    if not absaetze:
        return ""
    hook = absaetze[0]
    frage = next((a for a in reversed(absaetze[1:]) if redaktion.hat_kommentar_frage("x.\n\n" + a)), None)
    teile = [hook] + ([frage] if frage else [])
    if len("\n\n".join(teile)) > max_zeichen:
        teile = [hook]
    if len(hook) > max_zeichen:
        teile = [hook[:max_zeichen - 1].rsplit(" ", 1)[0].rstrip(",;:–- ") + "…"]
    teile = _mit_emoji(teile, max_zeichen)
    for z in extras or []:
        if z and len("\n\n".join(teile + [z])) <= max_zeichen:
            teile.append(z)
    return "\n\n".join(teile)


GESAMT_MAX = 200     # Facebook zaehlt die Hashtags mit (Tipp im Business-Dashboard 14.11.)
TAGS_MIN = 3


def mit_tags(text: str, extras: list[str], tags: list[str], gesamt: int = GESAMT_MAX, extras_zuerst: bool = False) -> str:
    """Ganze Beschreibung inklusive Hashtags hoechstens `gesamt` Zeichen: Hook + Frage, dann so viele Hashtags wie passen
    (mindestens die ersten 3 = Sternzeichen bzw. Thema), Zusatzzeilen (Folgen, Speichern) nur, wenn noch Platz ist."""
    rumpf = kurz(text, [], gesamt)
    def laenge(teile):
        return len("\n\n".join(t for t in teile if t))
    if extras_zuerst:            # z. B. Reel-Ausblick ("Holnap: …") wichtiger als die Hashtags 4-6
        teile = [rumpf] + [z for z in extras or [] if z]
        while len(teile) > 1 and laenge(teile + [" ".join(tags[:min(TAGS_MIN, len(tags))])]) > gesamt:
            teile.pop()
        k = len(tags)
        while k > min(TAGS_MIN, len(tags)) and laenge(teile + [" ".join(tags[:k])]) > gesamt:
            k -= 1
        return "\n\n".join(t for t in teile + [" ".join(tags[:k])] if t)
    k = len(tags)
    while k > min(TAGS_MIN, len(tags)) and laenge([rumpf, " ".join(tags[:k])]) > gesamt:
        k -= 1
    zeile = " ".join(tags[:k])
    teile = [rumpf]
    for z in extras or []:
        if z and laenge(teile + [z, zeile]) <= gesamt:
            teile.append(z)
    return "\n\n".join(t for t in teile + [zeile] if t)


def _mit_emoji(teile: list[str], max_zeichen: int) -> list[str]:
    """Kurztext ohne Emoji wirkt im Feed nackt: hinter den Hook die Symbole der genannten Sternzeichen (sonst 🌙),
    hinter die Frage ein 👇 -- nur, solange es in max_zeichen passt."""
    import tagesplan
    teile = list(teile)
    if teile and not _EMOJI.search(teile[0]):
        klein = teile[0].lower()
        idx = sorted(tagesplan.zeichen_im_text(teile[0]), key=lambda i: min(
            [klein.find(n.lower()) for n in paket.medien.ZEICHEN_NAMEN[i] if n.lower() in klein] or [999]))[:3]
        zusatz = " " + ("".join(paket.medien.ZEICHEN_GLYPHE[i] + "\ufe0f" for i in idx) if idx else "🌙")
        if len("\n\n".join(teile)) + len(zusatz) <= max_zeichen:
            teile[0] += zusatz
    if len(teile) > 1 and not _EMOJI.search(teile[-1]) and len("\n\n".join(teile)) + 2 <= max_zeichen:
        teile[-1] += " 👇"
    return teile


fb_kurz = kurz        # alter Name (Tests, Dashboard-Vorschau)


def reel_ausblick(post: dict) -> str:
    """Bei Reels: „Holnap: A nap 3 szerencsése 🍀 – kövess, hogy ne maradj le!“ (Grund zum Folgen)."""
    if post.get("art") != "reel":
        return ""
    try:
        import reel
        a = reel.ausblick(post)
    except Exception:  # noqa: BLE001
        return ""
    if not a:
        return ""
    sp = (post.get("sprache") or "en")[:2]
    return f"🔮 {a} – {reel.AUSBLICK_FOLGEN.get(sp, reel.AUSBLICK_FOLGEN['en'])}!"


def text_fuer(post: dict, plattform: str) -> str:
    if plattform == "pinterest":
        return pinterest_text(post)
    if plattform == "tiktok":
        return tiktok_text(post)
    if plattform == "linkedin":
        sprache = post.get("sprache") or "en"
        teile = [linkedin_text(post), f"{LI_LINK.get(sprache, LI_LINK['en'])}: {post_link(post)}"]
        if post.get("hashtags"):
            teile.append(" ".join(seo_tags(post, "linkedin")))
        return "\n\n".join(t for t in teile if t)
    text = post.get("text") or ""
    if post.get("art") in ("post", "reel"):
        # genau eine leichte Frage zum Kommentieren (steht meist schon da -- dann bleibt alles, wie es ist)
        m = post.get("meta") or {}
        antworten = len(m.get("bild_punkte") or []) if post.get("art") == "post" and m.get("thema") == "Mitmachen" else 0
        text = redaktion.mit_kommentar_frage(text, post.get("sprache") or "en", f"p{post.get('id')}", antworten,
                                             ein_zeichen(post) is not None)
    teile = [_luftig(text)]
    if plattform == "facebook" and post.get("art") != "story":
        # kein Link-Hinweis im Text (Wunsch von Attila); steht er mitten in einem langen Satz, bleibt er sinngemaess
        teile[0] = _ohne_bio(_ohne_link_hinweis(teile[0]), post.get("sprache") or "de")
        # Facebook-Tipp: 100-200 Zeichen INKLUSIVE Hashtags -> Hook + Frage + Hashtags, Folgen-Bitte nur wenn Platz
        sprache = post.get("sprache") or "en"
        aus = reel_ausblick(post)
        return mit_tags(teile[0], [aus or FB_FOLGEN.get(sprache, FB_FOLGEN["en"])], seo_tags(post, "facebook"), extras_zuerst=bool(aus))
    if plattform == "instagram" and post.get("art") != "story":
        sprache = post.get("sprache") or "en"
        aus = reel_ausblick(post)
        return mit_tags(_ohne_link_hinweis(teile[0]), [aus or IG_SPEICHERN.get(sprache, IG_SPEICHERN["en"])],
                        seo_tags(post, "instagram"), extras_zuerst=bool(aus))
    if post.get("hashtags"):
        # Auf Facebook wirken viele Hashtags wie Werbung -- dort nur drei; Instagram nimmt hoechstens 5 je Beitrag.
        # seo_tags: Thema zuerst, dazu das Sternzeichen und ein grosser Such-Hashtag (#astrology ...)
        teile.append(" ".join(seo_tags(post, plattform if plattform in ("facebook", "instagram") else "instagram")))
    return "\n\n".join(t for t in teile if t)


# Instagram zeigt Fremden fast nur Reels: an diesen Wochentagen bleibt der Feed-Post ein Karussell (Mo, Mi, Fr),
# an den anderen wird er auf Instagram und Facebook als Reel aus seinen Folien gepostet (Diashow).
KARUSSELL_TAGE = (0, 2, 4)


def als_diashow(post: dict, tag: date | None = None) -> bool:
    tag = tag or datetime.now(himmel.WIEN).date()
    return post.get("art") == "post" and tag.weekday() not in KARUSSELL_TAGE


def medien_url(post: dict, nr: int = 1, art: str | None = None) -> str:
    """Oeffentliche, signierte Adresse, von der Instagram Bild oder Video holt (nr > 1: Karussell-Folie)."""
    art = art or ("reel" if post.get("art") == "reel" else (f"folie{nr}" if nr > 1 else paket.medien.standard_format(post)))
    fp = paket._fingerabdruck(post, art)
    endung = "mp4" if art in ("reel", "diashow") else "jpg"
    sig = meta.signiere(f"{post['id']}:{art}:{fp}")
    return f"{meta.basis_url()}/oeffentlich/medien/{post['id']}-{art}-{sig}.{endung}"


def oeffentliches_medium(name: str) -> tuple[bytes, str] | None:
    """Gegenstueck zu medien_url: liefert die Datei nur bei passender Signatur."""
    try:
        stamm, endung = name.rsplit(".", 1)
        pid, art, sig = stamm.split("-", 2)
        post = db.lade_post(int(pid))
    except (ValueError, TypeError):
        return None
    if not post or not (art in ("feed", "story", "reel", "diashow") or re.fullmatch(r"folie([2-9]|10)", art)):
        return None
    fp = paket._fingerabdruck(post, art)
    if sig != meta.signiere(f"{post['id']}:{art}:{fp}"):
        return None
    if art == "reel":
        return paket._rendere_video(post), "video/mp4"
    if art == "diashow":
        return paket.rendere_diashow(post), "video/mp4"
    if art.startswith("folie"):
        return paket.hole_folie(post, int(art[5:])), "image/jpeg"
    return paket.hole_bild(post, art), "image/jpeg"


def _freigegeben(post: dict, e: dict) -> tuple[bool, str]:
    st = post.get("status") or "entwurf"
    if st == "gestoppt":
        return False, "gestoppt"
    if e["modus"] == "freigabe" and st not in ("freigegeben", "gepostet"):
        return False, "warte"
    # Ernster Befund der Qualitaetspruefung (heikle Versprechen, falsche Sprache, Link ...): erst nach deiner
    # Freigabe. Kleinigkeiten (Laenge, Zahl der Hashtags) halten den Post nicht auf.
    if redaktion.schwer((post.get("meta") or {}).get("pruefung") or []) and st not in ("freigegeben", "gepostet"):
        return False, "warte"
    return True, ""


def veroeffentliche(zeile: dict, post: dict, e: dict | None = None) -> dict:
    p, art = zeile["plattform"], post.get("art") or "post"
    if not passt(p, art):
        raise ValueError("Auf TikTok gehen nur Reels (Videos)." if p == "tiktok" else
                         "Auf Pinterest gehen nur Feed-Posts, Storys und Reels." if p == "pinterest" else "Storys gibt es auf LinkedIn nicht.")
    text = text_fuer(post, p)
    if p == "pinterest":
        link = pinterest.ziel_link(post, link_basis())
        alt = post.get("untertitel") or post.get("titel")
        if art == "reel":
            return pinterest.poste_video(paket._rendere_video(post), pin_titel(post), text, link,
                                         post.get("sprache") or "en", alt=alt, zeichen=ein_zeichen(post))
        bild = paket.hole_bild(pin_fassung(post), "story" if art == "story" else "feed")
        return pinterest.poste_pin(bild, pin_titel(post), text, link, post.get("sprache") or "en", alt=alt,
                                   zeichen=ein_zeichen(post))
    if p == "tiktok":
        return tiktok.poste_video(paket.rendere_tiktok(post), text, (e or einstellungen()).get("tiktok_modus", "entwurf"))
    if p == "linkedin":
        alt = post.get("titel") or "Soraya"
        if art == "reel":
            return linkedin.poste("reel", text, video=paket._rendere_video(post), bild=paket.hole_bild(post), alt=alt)
        if paket.medien.anzahl_bilder(post) > 1:
            return linkedin.poste("post", text, bilder=paket.hole_karussell(post), alt=alt)
        return linkedin.poste("post", text, bild=paket.hole_bild(post), alt=alt)
    # Wiederholung nach einem Fehler: lief der erste Versuch doch durch (z. B. Zeitueberschreitung nach dem
    # Veroeffentlichen)? Dann nicht noch einmal posten, sondern den vorhandenen Beitrag nehmen.
    if p in ("instagram", "facebook") and (zeile.get("versuche") or 0) > 0:
        schon = meta.schon_gepostet(p, text)
        if schon:
            return schon
    if p == "facebook":
        if art == "reel":
            return meta.poste_facebook("reel", text, video=paket._rendere_video(post))
        if art == "post" and (als_diashow(post) or paket.medien.anzahl_bilder(post) > 1):
            # Facebook-Zahlen (08.11.): Reels 98,6 % der Aufrufe, Karussells 1 % -> Feed-Post auf Facebook JEDEN Tag
            # als Reel aus den Folien (Instagram behaelt Mo/Mi/Fr das Karussell)
            return meta.poste_facebook("reel", text, video=paket.rendere_diashow(post))
        if art == "post" and paket.medien.anzahl_bilder(post) > 1:
            return meta.poste_facebook(art, text, bilder=paket.hole_karussell(post))
        return meta.poste_facebook(art, text, bild=paket.hole_bild(post))
    if art == "reel":
        paket._rendere_video(post)       # vorher erzeugen, damit Instagram es sofort holen kann
    elif als_diashow(post):
        paket.rendere_diashow(post)
        return meta.poste_instagram("reel", text, medien_url(post, art="diashow"))
    elif art == "post" and paket.medien.anzahl_bilder(post) > 1:
        paket.hole_karussell(post)
        n = paket.medien.anzahl_bilder(post)
        return meta.poste_instagram(art, text, medien_url(post), medien_urls=[medien_url(post, i) for i in range(1, n + 1)])
    else:
        paket.hole_bild(post)
    return meta.poste_instagram(art, text, medien_url(post))


def fuehre_aus(jetzt: datetime | None = None, e: dict | None = None) -> list[dict]:
    e = e or einstellungen()
    jetzt = jetzt or datetime.now(himmel.WIEN)
    ergebnisse = []
    for zeile in db.faellige_veroeffentlichungen(jetzt, MAX_VERSUCHE):
        post = db.lade_post(zeile["post_id"])
        if not post:
            continue
        if jetzt - zeile["geplant_um"] > timedelta(hours=12):
            db.setze_veroeffentlichung(zeile["id"], "verpasst", fehler="Mehr als 12 Stunden zu spät – nicht nachgeholt.")
            continue
        if zeile["plattform"] in NUR_ERSTES_REEL and platz(post) == "reel2":     # schon geplante alte Termine
            db.setze_veroeffentlichung(zeile["id"], "abgebrochen", fehler=REEL2_NUR)
            continue
        if not sprache_passt(post, zeile["plattform"], e):
            db.setze_veroeffentlichung(zeile["id"], "abgebrochen", fehler="Sprache der Plattform geändert – geht nicht raus.")
            continue
        if db.platz_belegt(post["id"], zeile["plattform"]):
            db.setze_veroeffentlichung(zeile["id"], "abgebrochen", fehler="Für diesen Platz ging heute schon ein Post raus.")
            continue
        ok, grund = _freigegeben(post, e)
        if not ok:
            if grund == "gestoppt":
                db.setze_veroeffentlichung(zeile["id"], "abgebrochen", fehler="Auf „Nicht posten“ gesetzt.")
            continue                                   # "warte": spaeter noch einmal ansehen
        if not db.beanspruche_veroeffentlichung(zeile):
            continue                                   # ein anderer Durchlauf (z. B. waehrend eines Deploys) postet schon
        try:
            r = veroeffentliche(zeile, post, e)
            db.setze_veroeffentlichung(zeile["id"], "fertig", extern_id=r.get("id"), url=r.get("url"),
                                       extern_stand=r.get("stand"))
            ergebnisse.append({"id": zeile["id"], "status": "fertig"})
        except Exception as ex:  # noqa: BLE001 -- landet im Protokoll
            db.setze_veroeffentlichung(zeile["id"], "fehler", fehler=str(ex)[:400])
            ergebnisse.append({"id": zeile["id"], "status": "fehler", "fehler": str(ex)[:200]})
            print(f"[Posten] {zeile['plattform']} Post {post['id']}: FEHLER {ex}", flush=True)
            continue
        if db.alle_veroeffentlicht(post["id"]):
            db.aendere_post(post["id"], {"status": "gepostet"})
    return ergebnisse


_ZAHLEN = {"zuletzt": 0.0}
ZAHLEN_ALLE_S = 6 * 3600


def _merke(plattform: str, zeilen: list[dict]) -> int:
    n = 0
    for z in zeilen:
        if "fehler" not in z:
            db.speichere_zahlen(z["post_id"], plattform, z.get("reaktionen", 0), z.get("kommentare", 0),
                                z.get("geteilt", 0), z.get("reichweite"), z.get("gespeichert"), z.get("aufrufe"))
            n += 1
    return n


ABRUF = "zahlen_abruf"


def merke_abruf(plattform: str, ok: int, fehler: int, meldung: str | None = None) -> None:
    """Wie der letzte Zahlen-Abruf einer Plattform lief (fuer den Hinweis in „Wirkung“)."""
    d = db.lade_einstellung(ABRUF, {}) or {}
    d[plattform] = {"am": datetime.now(himmel.WIEN).isoformat(timespec="minutes"), "ok": ok, "fehler": fehler,
                    "meldung": (meldung or "")[:300] or None}
    db.setze_einstellung(ABRUF, d)


def abruf_stand() -> dict:
    return db.lade_einstellung(ABRUF, {}) or {}


# Selbst hochgeladene Facebook-Reels (Platz "Lade ich selbst hoch", seit 18.11.): Soraya kennt ihre ID nicht und holte
# darum keine Zahlen -- "Erreicht" im Content Studio blieb flach (05.12.). Jetzt werden die Reels der Seite gelesen und
# ueber den Text (Hook am Anfang) unseren Reels zugeordnet; was nicht passt, zaehlt trotzdem bei Facebook mit.
FB_REELS = "facebook_reels"
FB_REELS_TAGE = 120
FB_ABGLEICH_TAGE = 35


def _fb_zeit(s: str | None) -> datetime | None:
    try:
        return datetime.strptime(str(s), "%Y-%m-%dT%H:%M:%S%z")
    except (TypeError, ValueError):
        return None


def _fb_schluessel(post: dict) -> list[str]:
    """Texte, mit denen eine selbst hochgeladene Reel-Beschreibung beginnen kann (Titel, Hook, erste Textzeile)."""
    m = post.get("meta") or {}
    erste = next((z for z in (post.get("text") or "").splitlines() if z.strip()), "")
    out = []
    for t in (post.get("titel"), m.get("hook"), erste):
        k = tiktok._kern(t)
        if len(k) >= 12 and k[:40] not in out:
            out.append(k[:40])
    return out


def fb_reels_zuordnen(posts: list[dict], videos: list[dict]) -> dict[str, int]:
    """{video_id: post_id}: Beschreibung enthaelt den Anfang von Titel/Hook/erster Zeile, Video hoechstens 1 Tag vor
    bis 4 Tage nach dem geplanten Tag des Reels."""
    out, vergeben = {}, set()
    for v in sorted(videos, key=lambda x: str(x.get("created_time") or "")):
        text = tiktok._kern(v.get("description"))[:400]
        zeit = _fb_zeit(v.get("created_time"))
        if not text:
            continue
        for p in posts:
            if p["id"] in vergeben:
                continue
            tag = p.get("geplant_fuer")
            if zeit and isinstance(tag, date) and not (-1 <= (zeit.astimezone(himmel.WIEN).date() - tag).days <= 4):
                continue
            if any(k in text for k in _fb_schluessel(p)):
                out[str(v["id"])] = p["id"]
                vergeben.add(p["id"])
                break
    return out


def facebook_reels_abgleichen(jetzt: datetime | None = None) -> dict:
    """Reels der Seite lesen, selbst hochgeladene unseren Reels zuordnen (dann holt merke_facebook ihre Zahlen wie
    sonst) und die uebrigen mit Aufrufen/Reaktionen merken (zaehlen in „Wirkung“ bei Facebook mit)."""
    jetzt = jetzt or datetime.now(himmel.WIEN)
    seit = jetzt - timedelta(days=FB_ABGLEICH_TAGE)
    videos = [v for v in meta.facebook_seiten_reels(80) if (_fb_zeit(v.get("created_time")) or jetzt) >= seit]
    gepostet = db.lade_gepostete("facebook", seit, limit=500)
    bekannt = {str(e.get("extern_id")) for e in gepostet}
    mit_fb = {e["post_id"] for e in gepostet}
    posts = [p for p in db.lade_posts_zeitraum(seit.date(), jetzt.date() + timedelta(days=1))
             if p.get("art") == "reel" and p["id"] not in mit_fb]
    frei = [v for v in videos if str(v.get("id")) not in bekannt]
    zuordnung = fb_reels_zuordnen(posts, frei)
    neu = []
    for vid, pid in zuordnung.items():
        v = next(x for x in frei if str(x.get("id")) == vid)
        url = v.get("permalink_url") or ""
        url = ("https://www.facebook.com" + url) if url.startswith("/") else (url or None)
        db.merke_extern_gepostet(pid, "facebook", vid, url, _fb_zeit(v.get("created_time")))
        neu.append({"post_id": pid, "extern_id": vid, "url": url, "art": "reel",
                    "aktualisiert": _fb_zeit(v.get("created_time")), "titel": None})
    if neu:            # sofort messen -- auch Reels, die schon aelter als die 14 Tage des normalen Abrufs sind
        _merke("facebook", [z for z in meta.facebook_reaktionen(neu) if "fehler" not in z])
    alt = ((db.lade_einstellung(FB_REELS, {}) or {}).get("videos")) or {}
    for v in videos:
        vid, zeit = str(v.get("id") or ""), _fb_zeit(v.get("created_time"))
        if not vid or not zeit:
            continue
        pid = zuordnung.get(vid) or (alt.get(vid) or {}).get("post_id")
        eintrag = {"zeit": zeit.isoformat(timespec="minutes"), "titel": (v.get("description") or "").strip()[:80],
                   "url": v.get("permalink_url"), "post_id": pid}
        if not pid and vid not in bekannt and jetzt - zeit <= timedelta(days=14):
            try:
                eintrag.update(meta.facebook_reel_zahlen(vid))
            except Exception as ex:  # noqa: BLE001
                print(f"[Posten] Facebook-Reel {vid} ohne Zahlen: {ex}", flush=True)
        alt[vid] = {**(alt.get(vid) or {}), **eintrag}
    grenze = (jetzt - timedelta(days=FB_REELS_TAGE)).isoformat()[:16]
    db.setze_einstellung(FB_REELS, {"videos": {k: x for k, x in alt.items() if x["zeit"] >= grenze}})
    return {"gefunden": len(videos), "zugeordnet": len(zuordnung)}


def facebook_reels() -> list[dict]:
    """Die gemerkten Reels der Facebook-Seite (ohne API-Aufruf), aelteste zuerst."""
    v = ((db.lade_einstellung(FB_REELS, {}) or {}).get("videos")) or {}
    return sorted(({"id": k, **x} for k, x in v.items()), key=lambda x: x["zeit"])


def merke_facebook(zeilen: list[dict]) -> int:
    zeilen = [z for z in zeilen if not z.get("nicht_messbar")]     # Storys: Facebook gibt keine Zahlen
    n = _merke("facebook", zeilen)
    fehler = [z for z in zeilen if "fehler" in z]
    merke_abruf("facebook", n, len(fehler), fehler[0]["fehler"] if fehler else None)
    if fehler:
        print(f"[Posten] Facebook: {len(fehler)} Beitrag/Beitraege ohne Zahlen, z. B. {fehler[0]['fehler']}", flush=True)
    return n


def merke_follower(anzahl: int | None, heute: date | None = None, schluessel: str = "instagram_follower") -> None:
    """Follower je Tag (90 Tage), damit Wirkung den Zuwachs zeigen kann (Instagram, TikTok)."""
    if anzahl is None:
        return
    d = db.lade_einstellung(schluessel, {}) or {}
    verlauf = d.get("verlauf") or {}
    verlauf[(heute or datetime.now(himmel.WIEN).date()).isoformat()] = int(anzahl)
    verlauf = dict(sorted(verlauf.items())[-90:])
    db.setze_einstellung(schluessel, {"verlauf": verlauf})


def follower_stand(schluessel: str = "instagram_follower") -> dict:
    """Aktuelle Follower und Zuwachs gegen vor 7 Tagen (aus dem gemerkten Verlauf)."""
    verlauf = (db.lade_einstellung(schluessel, {}) or {}).get("verlauf") or {}
    if not verlauf:
        return {}
    tage = sorted(verlauf)
    jetzt = verlauf[tage[-1]]
    grenze = (date.fromisoformat(tage[-1]) - timedelta(days=7)).isoformat()
    frueher = [t for t in tage if t <= grenze]
    return {"follower": jetzt, "am": tage[-1], "zuwachs_7": jetzt - verlauf[frueher[-1]] if frueher else None}


def follower_verlauf(schluessel: str = "instagram_follower") -> dict:
    """{iso-datum: follower} (bis zu 90 Tage, aelteste zuerst) fuer die Wachstumskurve im Zahlen-Cockpit."""
    return dict(sorted(((db.lade_einstellung(schluessel, {}) or {}).get("verlauf") or {}).items()))


def facebook_follower_merken() -> None:
    """Follower der Facebook-Seite merken (fuer den Zuwachs im Zahlen-Cockpit). Fehler stoppen nichts."""
    try:
        merke_follower(meta.facebook_konto().get("follower"), schluessel="facebook_follower")
    except Exception as ex:  # noqa: BLE001
        print(f"[Posten] Facebook-Follower nicht geholt: {ex}", flush=True)


def zahlen_instagram(seit: datetime, limit: int = 60) -> dict:
    """Instagram-Zahlen holen und merken. Rueckgabe wie meta.instagram_zahlen."""
    jetzt = datetime.now(himmel.WIEN)
    # abgelaufene Storys (> 24 h) liefert Instagram nicht mehr -- die gemerkten Zahlen bleiben stehen
    eintraege = [x for x in db.lade_gepostete("instagram", seit, limit=limit)
                 if x.get("art") != "story" or not x.get("aktualisiert") or jetzt - x["aktualisiert"] < STORY_LEBEN]
    r = meta.instagram_zahlen(eintraege)
    _merke("instagram", r["beitraege"])
    try:
        merke_follower(meta.instagram_konto().get("follower"))
    except Exception as ex:  # noqa: BLE001
        print(f"[Posten] Instagram-Follower nicht geholt: {ex}", flush=True)
    return r


_TIKTOK_STAND: dict = {}      # wie viele Videos TikTok beim letzten Abruf geliefert hat (fuers Dashboard)


TIKTOK_VIDEOS = "tiktok_videos"
TIKTOK_VIDEOS_TAGE = 120


def merke_tiktok_videos(liste: list[dict], zugeordnet: dict, jetzt: datetime | None = None) -> None:
    """Alle TikTok-Videos des Kontos mit ihren Zahlen merken -- auch die ohne Soraya-Post (selbst gemacht),
    damit TikTok in „Wirkung“ ueberall mitzaehlt. Aeltere Eintraege bleiben stehen (bis 120 Tage)."""
    jetzt = jetzt or datetime.now(timezone.utc)
    alt = ((db.lade_einstellung(TIKTOK_VIDEOS, {}) or {}).get("videos")) or {}
    for v in liste:
        vid, ct = str(v.get("id") or ""), v.get("create_time")
        if not vid or not ct:
            continue
        alt[vid] = {"zeit": datetime.fromtimestamp(int(ct), timezone.utc).isoformat(timespec="minutes"),
                    "titel": ((v.get("title") or v.get("video_description") or "").strip())[:80],
                    "aufrufe": int(v.get("view_count") or 0), "gefaellt": int(v.get("like_count") or 0),
                    "kommentare": int(v.get("comment_count") or 0), "geteilt": int(v.get("share_count") or 0),
                    "url": v.get("share_url"), "post_id": zugeordnet.get(vid)}
    grenze = (jetzt - timedelta(days=TIKTOK_VIDEOS_TAGE)).isoformat()
    db.setze_einstellung(TIKTOK_VIDEOS, {"videos": {k: x for k, x in alt.items() if x["zeit"] >= grenze[:16]}})


def tiktok_videos() -> list[dict]:
    """Die gemerkten TikTok-Videos (ohne API-Aufruf), aelteste zuerst."""
    v = ((db.lade_einstellung(TIKTOK_VIDEOS, {}) or {}).get("videos")) or {}
    return sorted(({"id": k, **x} for k, x in v.items()), key=lambda x: x["zeit"])


def zahlen_pinterest(seit: datetime) -> list[dict]:
    """Je Pin der letzten Tage: Anzeigen (= erreicht), Gespeichert, Klicks; dazu die Follower des Kontos.
    Pins aus dem Testmodus gibt es im echten Pinterest nicht -> die zaehlen still als Fehler."""
    v = pinterest.verbindung()
    if not v.get("verbunden") or v.get("sandbox"):
        return []
    token = pinterest.gueltiger_token()
    zeilen, fehler = [], []
    # Zusatz-Pins (Folien, Sternzeichen-Pin) zaehlen zum Feed-Post, an dem sie haengen
    extra: dict[int, dict] = {}
    try:
        for x in db.lade_pins(seit, status="fertig", limit=200):
            if not x.get("extern_id"):
                continue
            try:
                m = pinterest.pin_zahlen(x["extern_id"], token)
            except Exception as ex:  # noqa: BLE001
                fehler.append(str(ex)[:200])
                continue
            db.speichere_pin_zahlen(x["id"], m["anzeigen"], m["gespeichert"], m["klicks"] + m["link_klicks"])
            summe = extra.setdefault(x["post_id"], {"anzeigen": 0, "gespeichert": 0, "klicks": 0, "link_klicks": 0})
            for k in summe:
                summe[k] += m[k]
    except Exception as ex:  # noqa: BLE001 -- Zusatz-Pins sind ein Extra
        print(f"[Posten] Zahlen der Zusatz-Pins nicht geholt: {ex}", flush=True)
    for z in db.lade_gepostete("pinterest", seit, limit=80):
        try:
            m = pinterest.pin_zahlen(z["extern_id"], token)
        except Exception as ex:  # noqa: BLE001 -- ein Pin ohne Zahlen haelt die anderen nicht auf
            fehler.append(str(ex)[:200])
            continue
        for k, v in (extra.get(z["post_id"]) or {}).items():
            m[k] += v
        db.speichere_zahlen(z["post_id"], "pinterest", 0, 0, 0, reichweite=m["anzeigen"], gespeichert=m["gespeichert"],
                            aufrufe=m["klicks"] + m["link_klicks"])
        zeilen.append({"post_id": z["post_id"], **m})
    merke_abruf("pinterest", len(zeilen), len(fehler), fehler[0] if fehler and not zeilen else None)
    try:
        merke_follower(pinterest.follower(token), schluessel="pinterest_follower")
    except Exception as ex:  # noqa: BLE001
        print(f"[Posten] Pinterest-Follower nicht geholt: {ex}", flush=True)
    return zeilen


def zahlen_tiktok(seit: datetime) -> list[dict]:
    """TikTok-Videos (video.list) unseren Reels zuordnen und die Zahlen merken."""
    z = tiktok.zugang() or {}
    if not tiktok.zahlen_erlaubt(z):
        return []
    try:
        liste = tiktok.videos(40)
    except tiktok.TikTokFehler as ex:
        if "Recht" in str(ex) or "scope" in str(ex).lower():
            z["zahlen_fehlt"] = True
            db.setze_einstellung(tiktok.SCHLUESSEL, z)
        raise
    _TIKTOK_STAND.update(gefunden=len(liste), am=datetime.now(himmel.WIEN).isoformat(timespec="minutes"))
    zeilen = tiktok.zuordnen(db.lade_gepostete("tiktok", seit, limit=60), liste)
    # selbst hochgeladene Videos (z. B. aus dem Wochenpaket): ueber den Titel den Reels zuordnen
    schon = {z_["post_id"] for z_ in zeilen}
    benutzt = {str(z_.get("url")) for z_ in zeilen}
    reels = [{"post_id": p["id"], "titel": p.get("titel")} for p in db.lade_posts(200, von=seit.date())
             if p.get("art") == "reel" and p["id"] not in schon]
    zeilen += [x for x in tiktok.zuordnen_nach_titel(reels, [v for v in liste if str(v.get("share_url")) not in benutzt])]
    for x in zeilen:
        vid = x.pop("_video", None)
        if vid and vid != "None":
            # selbst gepostet/hochgeladen: ohne fertigen Eintrag gingen die Zahlen verloren
            db.merke_extern_gepostet(x["post_id"], "tiktok", vid, x.get("url"), x.get("gepostet"))
            x["video_id"] = vid
    _merke("tiktok", zeilen)
    merke_tiktok_videos(liste, {x.get("video_id"): x["post_id"] for x in zeilen if x.get("video_id")})
    try:
        k = tiktok.konto()
        if k:
            merke_follower(k.get("follower"), schluessel="tiktok_follower")
    except Exception as ex:  # noqa: BLE001
        print(f"[Posten] TikTok-Follower nicht geholt: {ex}", flush=True)
    return zeilen


# Instagram-Storys verschwinden nach 24 Stunden -- und mit ihnen die Zahlen. Darum werden sie eigens
# gemessen, solange sie noch zu sehen sind: rund 2 und rund 20 Stunden nach dem Posten.
STORY_MESSUNG_H = (2, 20)
STORY_LEBEN = timedelta(hours=24)


def _story_faellig(s: dict, jetzt: datetime) -> bool:
    gepostet = s.get("gepostet")
    if not gepostet or not s.get("extern_id"):
        return False
    alter = jetzt - gepostet
    if alter >= STORY_LEBEN:
        return False
    for h in sorted(STORY_MESSUNG_H, reverse=True):
        if alter >= timedelta(hours=h):
            return not s.get("zahlen_am") or s["zahlen_am"] < gepostet + timedelta(hours=h)
    return False


def miss_storys(jetzt: datetime | None = None) -> int:
    """Zahlen (Reichweite, Aufrufe, Antworten, Teilen) der Instagram-Storys holen, solange sie noch leben.
    Laeuft in jedem Durchlauf mit, fragt Instagram aber nur, wenn eine Story faellig ist."""
    jetzt = jetzt or datetime.now(himmel.WIEN)
    storys = [s for s in db.lade_gemerkte_zahlen("instagram", jetzt - STORY_LEBEN, limit=20)
              if s.get("art") == "story" and _story_faellig(s, jetzt)]
    if not storys or not meta.instagram_zahlen_erlaubt(meta.zugang("instagram")):
        return 0
    r = meta.instagram_zahlen([{**s, "aktualisiert": s["gepostet"]} for s in storys])
    return _merke("instagram", r["beitraege"])


def aktualisiere_zahlen(erzwingen: bool = False) -> int:
    """Reaktionen der Beitraege der letzten 14 Tage holen und merken (fuers Lernen): Facebook, Instagram
    (mit Insights-Recht auch Reichweite, Aufrufe, Speichern, Teilen), TikTok (video.list) und Pinterest
    (Anzeigen, Gespeichert, Klicks).
    Laeuft hoechstens alle 6 Stunden; ohne Verbindung passiert auf der Plattform nichts."""
    if not erzwingen and time.time() - _ZAHLEN["zuletzt"] < ZAHLEN_ALLE_S:
        return 0
    _ZAHLEN["zuletzt"] = time.time()
    seit = datetime.now(himmel.WIEN) - timedelta(days=14)
    v = meta.verbindungen()
    n = 0
    if v["facebook"]["verbunden"]:
        try:
            facebook_reels_abgleichen()
        except Exception as ex:  # noqa: BLE001 -- die normalen Facebook-Zahlen trotzdem holen
            print(f"[Posten] Facebook-Reels nicht abgeglichen: {ex}", flush=True)
        try:
            n += merke_facebook(meta.facebook_reaktionen(db.lade_gepostete("facebook", seit, limit=60)))
        except Exception as ex:  # noqa: BLE001 -- die anderen Plattformen trotzdem holen
            print(f"[Posten] Facebook-Zahlen nicht geholt: {ex}", flush=True)
            merke_abruf("facebook", 0, 1, str(ex))
        facebook_follower_merken()
    if v["instagram"]["verbunden"]:
        try:
            n += sum("fehler" not in z for z in zahlen_instagram(seit)["beitraege"])
        except Exception as ex:  # noqa: BLE001
            print(f"[Posten] Instagram-Zahlen nicht geholt: {ex}", flush=True)
    try:
        n += len(zahlen_tiktok(seit))
    except Exception as ex:  # noqa: BLE001
        print(f"[Posten] TikTok-Zahlen nicht geholt: {ex}", flush=True)
    try:
        n += len(zahlen_pinterest(seit))
    except Exception as ex:  # noqa: BLE001
        print(f"[Posten] Pinterest-Zahlen nicht geholt: {ex}", flush=True)
        merke_abruf("pinterest", 0, 1, str(ex))
    return n


def tiktok_nachpruefen() -> int:
    """Nach dem Hochladen fragt Soraya alle 5 Minuten (bis 48 h) bei TikTok nach, bis das Video im Posteingang
    bzw. veroeffentlicht ist. Meldet TikTok spaeter einen Fehler, wird der Termin ein Fehler -- ohne automatischen
    neuen Versuch (sonst kaeme das Video womoeglich doppelt an)."""
    n = 0
    for z in db.tiktok_nachzupruefen():
        if str(z["extern_id"] or "").isdigit():         # schon als oeffentliches Video zugeordnet
            db.setze_extern_stand(z["id"], "PUBLISH_COMPLETE")
            continue
        try:
            d = tiktok.status(z["extern_id"])
        except Exception as ex:  # noqa: BLE001 -- naechstes Mal wieder
            db.setze_extern_stand(z["id"], z.get("extern_stand") or "PROCESSING_UPLOAD")
            print(f"[Posten] TikTok-Stand für Post {z['post_id']} nicht geholt: {ex}", flush=True)
            continue
        st = d.get("status") or "PROCESSING_UPLOAD"
        if st == "FAILED":
            grund = d.get("fail_reason") or "unbekannt"
            # kein automatischer neuer Versuch: manchmal ist das Video trotzdem angekommen -> sonst doppelt
            db.tiktok_abgelehnt(z["id"], f"TikTok meldet nachträglich einen Fehler ({grund}). Bitte in der TikTok-App "
                                         f"nachsehen – fehlt das Video dort, mit „Jetzt: TikTok“ neu schicken.", MAX_VERSUCHE)
            print(f"[Posten] TikTok Post {z['post_id']}: abgelehnt ({grund})", flush=True)
        else:
            db.setze_extern_stand(z["id"], st)
        n += 1
    return n


def durchlauf(jetzt: datetime | None = None) -> dict:
    """Ein Durchlauf des Zeitplans (auch fuer Tests)."""
    if not _SPERRE.acquire(blocking=False):
        return {"uebersprungen": True}
    try:
        e = einstellungen()
        try:
            meta.instagram_verlaengern()
        except Exception as ex:  # noqa: BLE001
            print(f"[Posten] Instagram-Zugang nicht verlängert: {ex}", flush=True)
        try:
            tiktok.erneuern_wenn_noetig()
        except Exception as ex:  # noqa: BLE001
            print(f"[Posten] TikTok-Zugang nicht erneuert: {ex}", flush=True)
        try:
            aktualisiere_zahlen()
        except Exception as ex:  # noqa: BLE001
            print(f"[Posten] Reaktionen nicht geholt: {ex}", flush=True)
        try:
            miss_storys(jetzt)
        except Exception as ex:  # noqa: BLE001
            print(f"[Posten] Story-Zahlen nicht geholt: {ex}", flush=True)
        try:
            tiktok_nachpruefen()
        except Exception as ex:  # noqa: BLE001
            print(f"[Posten] TikTok-Stand nicht geprüft: {ex}", flush=True)
        if not e["an"]:
            return {"an": False}
        ergebnis = {"an": True, "geplant": planen(e, jetzt), "ausgefuehrt": fuehre_aus(jetzt, e)}
        if "pinterest" in _aktive_plattformen(e):
            try:
                import pin_extras
                ergebnis["pins"] = pin_extras.durchlauf(e, jetzt)
            except Exception as ex:  # noqa: BLE001 -- Zusatz-Pins halten das Posten nicht auf
                print(f"[Posten] Zusatz-Pins: {ex}", flush=True)
        return ergebnis
    finally:
        _SPERRE.release()


def jetzt_posten(post_id: int, plattform: str) -> dict:
    """Knopf "Jetzt posten" (auch zum Testen der Verbindung): sofort, unabhaengig vom Hauptschalter."""
    post = db.lade_post(post_id)
    if not post:
        raise ValueError("Post nicht gefunden.")
    if plattform not in PLATTFORMEN:
        raise ValueError("Unbekannte Plattform.")
    if not passt(plattform, post.get("art") or "post"):
        raise ValueError("Auf TikTok gehen nur Reels (Videos)." if plattform == "tiktok"
                         else "Storys gibt es auf LinkedIn nicht.")
    zid = db.plane_veroeffentlichung(post_id, plattform, datetime.now(himmel.WIEN), zurueckgeben=True)
    db.setze_veroeffentlichung(zid, "laeuft", versuch=True)
    try:
        r = veroeffentliche({"plattform": plattform}, post)
    except Exception as ex:
        db.setze_veroeffentlichung(zid, "fehler", fehler=str(ex)[:400])
        raise
    db.setze_veroeffentlichung(zid, "fertig", extern_id=r.get("id"), url=r.get("url"), extern_stand=r.get("stand"))
    if db.alle_veroeffentlicht(post_id):
        db.aendere_post(post_id, {"status": "gepostet"})
    return r


def zeitplan_starten(intervall_sekunden: int = 60) -> None:
    def schleife():
        time.sleep(30)
        while True:
            try:
                durchlauf()
            except Exception as ex:  # noqa: BLE001
                print(f"[Posten] Zeitplan-Fehler: {ex}", flush=True)
            time.sleep(intervall_sekunden)
    threading.Thread(target=schleife, name="posten-zeitplan", daemon=True).start()
