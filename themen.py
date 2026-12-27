"""
themen.py -- Themen-Pool und Themen-Sperre (Auftrag Attila 09.12.2026).

- idee(tag, info, benutzt): eine Themen-Idee aus inhalte/themen.json fuer das erste Reel und den Feed-Post
  (fester Anlass am Datum zuerst, sonst passend zum Wochentag und Himmel, dieselbe Idee hoechstens alle 60 Tage)
- tipp_schluessel(text): welche wiederkehrenden Tipps/Themen ein Text enthaelt ("nachricht_schreiben", "kerze" ...)
- befunde(post, frueher): derselbe Tipp darf hoechstens 1x in 7 Tagen vorkommen (Auftrag: „Schreib jemandem eine
  Nachricht“ kam in einer Woche 5x) -> Befund "Stil: Thema wiederholt"
- text(...): der Abschnitt fuer den Auftrag
"""
from __future__ import annotations

import json
import os
import re
from datetime import date

DATEI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "inhalte", "themen.json")
SPERRE_IDEE_TAGE = 60       # war 14; seit 27.12. genug Ideen je Format
SPERRE_TIPP_TAGE = 7

# wiederkehrende Tipps/Themen (alle Sprachen); Schluessel = theme_key
TIPPS = {
    "nachricht_schreiben": r"üzenet|írj (?:neki|valakinek|egy üzenetet)|hívd fel|Nachricht|schreib (?:ihm|ihr|jemandem)|"
                           r"\bmessage\b|text (?:them|someone)|messaggio|scrivi a qualcuno",
    "kerze_ritual": r"gyertyá|Kerze|candle|candela",
    "liste_schreiben": r"írj le (?:három|3|egy listát)|listát|schreib (?:drei|3) Dinge auf|Liste|write down (?:three|3)|"
                       r"\blist\b|scrivi (?:tre|3)",
    "aufraeumen": r"rendet rak|selejtez|takarít|aufräum|ausmisten|declutter|tidy|riordina",
    "spaziergang": r"sétál|séta|Spaziergang|spazier|\bwalk\b|passeggia",
    "nein_sagen": r"mondj nemet|nemet mond|nein sagen|say no|dire di no",
    "selbstwert_geld": r"túl olcsón|megérdemled|önértékel|Selbstwert|unter Wert|self-worth|undervalue|autostima",
}


def _laden() -> list[dict]:
    try:
        with open(DATEI, encoding="utf-8") as f:
            return json.load(f).get("themen") or []
    except (OSError, ValueError):
        return []


def _passt(t: dict, info: dict | None) -> bool:
    bed = t.get("passt_zu") or "immer"
    if bed == "immer":
        return True
    e = (info or {}).get("ereignisse") or {}
    if bed == "venus_winkel":
        return any("Venus" in (a.get("a"), a.get("b")) for a in (e.get("aspekte") or []) + (e.get("mond_aspekte") or []))
    if bed in ("vollmond", "neumond"):
        ziel = "full_moon" if bed == "vollmond" else "new_moon"
        tag = (info or {}).get("datum") or ""
        return any(p.get("phase") == ziel and str(p.get("exakt") or "")[:10] == tag for p in e.get("phasen") or [])
    return True


def anlass(tag: date) -> dict | None:
    """Fester Anlass an diesem Datum (ersetzt das Format des Nachmittag-Reels)."""
    return next((t for t in _laden() if t.get("datum") == tag.strftime("%m-%d") and t.get("jahr") in (None, tag.year)), None)


def idee(tag: date, info: dict | None = None, benutzt: set[str] | None = None, fmt: str | None = None) -> dict | None:
    """Idee fuer das Nachmittag-Reel: am Datum der feste Anlass, sonst eine Idee des Formats (60 Tage Sperre)."""
    benutzt = benutzt or set()
    fest = anlass(tag)
    if fest:
        return fest
    alle = [t for t in _laden() if _passt(t, info) and (fmt is None or t.get("format") == fmt)]
    alle = [t for t in alle if not t.get("datum")]
    frei = [t for t in alle if t["key"] not in benutzt] or (alle if fmt else [])     # lieber wiederholen als gar keine Idee
    am_tag = [t for t in frei if tag.weekday() in (t.get("tage") or [])]
    wahl = am_tag or frei
    if not wahl:
        return None
    return wahl[tag.toordinal() % len(wahl)]


def tipp_schluessel(text: str) -> set[str]:
    return {k for k, muster in TIPPS.items() if re.search(muster, text or "", re.IGNORECASE)}


def _post_text(p: dict) -> str:
    sk = p.get("skript") or {}
    return " ".join([p.get("titel") or "", p.get("text") or "", sk.get("hook") or ""] + list(sk.get("einblendungen") or []))


def frueher_tipps(zeilen: list[dict], tag: date) -> dict[str, date]:
    """{tipp: Tag} aus den Posts der letzten 7 Tage (ohne den Tag selbst)."""
    out: dict[str, date] = {}
    for z in zeilen:
        d = z.get("geplant_fuer")
        if not isinstance(d, date) or d >= tag or (tag - d).days >= SPERRE_TIPP_TAGE:   # gleicher Wochentag = ok
            continue
        for k in tipp_schluessel(_post_text(z)):
            out.setdefault(k, d)
    return out


NAMEN = {"nachricht_schreiben": "jemandem schreiben / anrufen", "kerze_ritual": "Kerzen-Ritual",
         "liste_schreiben": "etwas aufschreiben / Liste", "aufraeumen": "Aufräumen",
         "spaziergang": "Spaziergang", "nein_sagen": "Nein sagen", "selbstwert_geld": "Selbstwert / unter Wert"}


def befunde(post: dict, frueher: dict[str, date]) -> list[str]:
    doppelt = sorted(tipp_schluessel(_post_text(post)) & set(frueher))
    return [f"Stil: Thema wiederholt – „{NAMEN.get(k, k)}“ kam schon am {frueher[k].strftime('%d.%m.')}; "
            "höchstens einmal in 7 Tagen, nimm ein anderes konkretes Bild" for k in doppelt]


def text(tag: date, info: dict | None, frueher: dict[str, date], benutzt: set[str],
         fmt: str | None = None) -> tuple[str, dict | None]:
    """fmt = Format des Nachmittag-Reels; ohne Themen-Format (Woche, Stopp, App-Reel) keine Idee. Das Morgen-Reel
    (napi üzenet) bekommt nie eine Idee (Wunsch Attila 09.12.)."""
    i = idee(tag, info, benutzt, fmt) if fmt else None
    teile = []
    if i:
        teile.append("THEMEN-IDEE HEUTE (NUR für das ZWEITE Reel; frei in die Zielsprache übertragen und an die "
                     f"HIMMELSDATEN anpassen): Hook-Idee „{i['hook_idee']}“ – Auflösung/Twist: {i['twist']}.")
    if frueher:
        teile.append("In den letzten 7 Tagen schon verwendet – heute NICHT wieder als Tipp oder Thema: "
                     + ", ".join(NAMEN.get(k, k) for k in sorted(frueher)) + ".")
    return "\n".join(teile), i
