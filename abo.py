"""
abo.py -- Beitraege NUR FUER ABONNENTEN (Facebook-Abos ab 5.000 Followern; Wunsch Attila 16.12.2026).

Facebook laesst Abo-Beitraege nicht automatisch posten -- Soraya bereitet Text und Bild vor, Attila postet sie selbst
mit „Nur für Abonnenten“. Erstellt wird nur auf Knopfdruck (keine Automatik, Kosten je Beitrag ~0,10-0,20 $).

Formate:
  woche   -- ausführliches Wochenhoroskop für alle 12 Zeichen (sonntags)
  monat   -- Monats-Ausblick + „A hónap száma“ (Numerologie, Zahlen im Code berechnet) (am 1. des Monats)
  ritual  -- Neumond- bzw. Vollmond-Ritual (am Tag des exakten Neu-/Vollmonds)
  traum   -- Álomfejtés: 2-3 Träume aus den Kommentaren (Eingabe), sanft und positiv gedeutet
  frage   -- Kérdezd Sorayát: Fragen aus den Kommentaren (Eingabe)

Gespeichert als soraya_posts mit quelle = 'abo' und OHNE geplant_fuer -- so landet nichts im Plan und nichts wird
automatisch gepostet (posten.planen ueberspringt 'abo' zusaetzlich).
"""
from __future__ import annotations

import threading
import time
from datetime import date, timedelta

import db
import himmel
import lektorat
import stil_pruefung
from claude import frage_json

QUELLE = "abo"
SPRACHE = "hu"
ETIKETT = "Csak előfizetőknek"
FORMATE = {
    "woche": "Heti horoszkóp – mind a 12 jegy",
    "monat": "Havi előrejelzés + a hónap száma",
    "ritual": "Újhold- / teliholdrituálé",
    "traum": "Álomfejtés",
    "frage": "Kérdezd Sorayát",
}
MIT_EINGABE = {"traum", "frage"}

# ---------------------------------------------------------------------------
# Numerologie (pythagoreisch): Zahlen fest im Code, die KI schreibt nur die Deutung
# ---------------------------------------------------------------------------
MEISTER = (11, 22, 33)


def reduziere(n: int, meister: bool = True) -> int:
    while n > 9 and not (meister and n in MEISTER):
        n = sum(int(z) for z in str(n))
    return n


def jahreszahl(jahr: int) -> int:
    """Universelles Jahr: 2027 -> 2+0+2+7 = 11 (Meisterzahl)."""
    return reduziere(sum(int(z) for z in str(jahr)))


def monatszahl(jahr: int, monat: int) -> int:
    """Universeller Monat: Jahr (einstellig) + Monat, reduziert. Jänner 2027 -> 2 + 1 = 3."""
    return reduziere(reduziere(jahreszahl(jahr), meister=False) + monat)


# ---------------------------------------------------------------------------
# Fertige Texte (ohne KI): Ankündigung, Willkommen, Vorteile fürs Facebook-Formular
# ---------------------------------------------------------------------------
TEXTE = {
    "vorteile": (
        "✨ Mit érsz el előfizetőként?\n"
        "⭐ Minden vasárnap: részletes heti horoszkóp mind a 12 jegynek\n"
        "🌙 Minden hónap elején: havi előrejelzés és a hónap száma (numerológia)\n"
        "🕯️ Újholdkor és teliholdkor: rituálé csak nektek\n"
        "💭 Havonta: álomfejtés – a ti álmaitokból\n"
        "💬 Havonta: Kérdezd Sorayát – válasz a kérdéseitekre\n"
        "🏅 Előfizetői jelvény a neved mellett"),
    "ankuendigung": (
        "🌙 Mostantól előfizethetsz Sorayára!\n\n"
        "Sokan kérdeztétek, hol olvashattok többet. Most itt a válasz: egy kis, meghitt kör azoknak, akik mélyebbre "
        "mennének a csillagokkal.\n\n"
        "⭐ Részletes heti horoszkóp minden vasárnap\n"
        "🌙 Havi előrejelzés és a hónap száma\n"
        "🕯️ Újhold- és teliholdrituálék\n"
        "💭 Álomfejtés és 💬 Kérdezd Sorayát\n\n"
        "Az „Előfizetés” gombot az oldal tetején találod. Köszönöm, hogy itt vagy! 💛\n\n"
        "#soraya #horoszkóp #asztrológia"),
    "reel": (
        "Hook: Mostantól közelebb lehetsz a csillagokhoz\n"
        "1. Minden vasárnap: részletes heti horoszkóp\n"
        "2. Havonta: előrejelzés, a hónap száma, álomfejtés\n"
        "3. Előfizetés: az „Előfizetés” gombbal az oldalon"),
    "willkommen": (
        "Szia, és nagyon köszönöm, hogy előfizettél! 💛\n\n"
        "Mostantól minden vasárnap megkapod a részletes heti horoszkópot, a hónap elején a havi előrejelzést és a hónap "
        "számát, újholdkor és teliholdkor pedig egy rituálét csak nektek.\n\n"
        "Ha van egy álmod vagy kérdésed, írd meg nyugodtan az előfizetői posztok alá – a legszebbekre válaszolok. ✨\n\n"
        "Soraya"),
}

# ---------------------------------------------------------------------------
# Was ist heute fällig?
# ---------------------------------------------------------------------------


def _phase_heute(tag: date) -> str | None:
    try:
        e = himmel.aufbereiten(himmel.hole_himmel(tag), tag, SPRACHE).get("ereignisse") or {}
    except Exception:  # noqa: BLE001
        return None
    for p in e.get("phasen") or []:
        if str(p.get("exakt") or "")[:10] == tag.isoformat() and p.get("phase") in ("new_moon", "full_moon"):
            return p["phase"]
    return None


def faellig(tag: date | None = None) -> list[dict]:
    """[{format, name, grund}] für heute (sonntags Woche, am 1. Monat, Neu-/Vollmond Ritual)."""
    tag = tag or himmel.heute()
    out = []
    if tag.weekday() == 6:
        out.append({"format": "woche", "name": FORMATE["woche"], "grund": "Heute ist Sonntag"})
    if tag.day == 1:
        out.append({"format": "monat", "name": FORMATE["monat"], "grund": "Heute ist der 1. des Monats"})
    ph = _phase_heute(tag)
    if ph:
        out.append({"format": "ritual", "name": FORMATE["ritual"],
                    "grund": "Heute ist Újhold" if ph == "new_moon" else "Heute ist Telihold"})
    return out


# ---------------------------------------------------------------------------
# Schreiben
# ---------------------------------------------------------------------------
SYSTEM = """Du schreibst Beiträge NUR FÜR ABONNENTEN der Facebook-Seite „Soraya Luxury Astrology“ (ungarische Leserinnen
über 30, Du-Form „te“). Abonnenten zahlen dafür – jeder Beitrag soll sich wertvoll, persönlich und ausführlicher als ein
normaler Post anfühlen.

Rangfolge: WAHR > LOGISCH > NATÜRLICHES UNGARISCH > VERSTÄNDLICH > POSITIV.
- WAHR: Nur Ereignisse aus den HIMMELSDATEN. Keine erfundenen Winkel, Daten, Zahlen. Numerologische Zahlen stehen im
  Auftrag – nicht selbst rechnen.
- Muttersprachliches Ungarisch, kurze Sätze, keine Fachwörter ohne Erklärung, keine Floskeln („ma ragyogsz“).
- Warm und hoffnungsvoll; konkrete Alltagsbilder; nie Angst machen; keine Heils-, Geld- oder Gesundheitsversprechen,
  keine medizinischen oder psychologischen Ratschläge.
- Kein Link, kein App-Hinweis (das ist ein Dankeschön für Abonnenten, keine Werbung). Höchstens 4 Emojis im ganzen Text.
- Am Ende ein kurzer Dank an die Abonnenten und eine echte Frage.

Felder: "titel" (höchstens 6 Wörter, fürs Bild), "untertitel" (höchstens 8 Wörter), "text" (der ganze Beitrag, Absätze mit
Leerzeile), "hashtags" (genau 3, immer #soraya)."""

SCHEMA = {"type": "object",
          "properties": {"titel": {"type": "string"}, "untertitel": {"type": "string"}, "text": {"type": "string"},
                         "hashtags": {"type": "array", "items": {"type": "string"}}},
          "required": ["titel", "untertitel", "text", "hashtags"], "additionalProperties": False}


def _auftrag(fmt: str, tag: date, eingabe: str, info: dict) -> str:
    himmel_text = himmel.als_text(info)
    if fmt == "woche":
        montag = tag + timedelta(days=1) if tag.weekday() == 6 else tag - timedelta(days=tag.weekday())
        a = (f"FORMAT: Ausführliches Wochenhoroskop für die Woche ab {montag.isoformat()} (Montag) für ALLE 12 Zeichen in der "
             "Reihenfolge Kos bis Halak. Zuerst 2–3 Sätze, was diese Woche am Himmel passiert (aus den HIMMELSDATEN, mit "
             "Wochentag). Dann je Zeichen ein eigener Absatz „♈ Kos – …“ mit 3–4 Sätzen: Stimmung der Woche, ein konkreter "
             "Tipp, der beste Tag. Jedes Zeichen anders. Titel z. B. „Heti horoszkóp előfizetőknek“.")
    elif fmt == "monat":
        jz, mz = jahreszahl(tag.year), monatszahl(tag.year, tag.month)
        a = (f"FORMAT: Monats-Ausblick für {tag.strftime('%Y-%m')} + „A hónap száma“. Teil 1: was diesen Monat am Himmel "
             "passiert (Neu- und Vollmond mit Datum und Zeichen, Zeichenwechsel, Stationen – nur aus den HIMMELSDATEN), je "
             "Zeichen EIN Satz. Teil 2 „A hónap száma“: Die universelle Zahl dieses Monats ist "
             f"{mz} (das Jahr {tag.year} hat die Zahl {jz}" + (", eine Meisterzahl" if jz in MEISTER else "") + "). Erkläre "
             "in 2–3 Sätzen, wofür diese Zahl steht und wie man sie im Alltag nutzt. Dann eine Anleitung zum Mitmachen: "
             f"„Számold ki a személyes hónapszámod: a születésnapod napja + hónapja + {tag.year} számjegyei + "
             f"{tag.month}, addig add össze a számjegyeket, amíg egyjegyű nem lesz (a 11 és a 22 mesterszám, azokat hagyd "
             "meg)“, mit einem durchgerechneten Beispiel, und je eine kurze Bedeutung für 1 bis 9. Frage am Ende: welche "
             "Zahl kam bei dir heraus?")
    elif fmt == "ritual":
        a = ("FORMAT: Ritual zum heutigen Neu- bzw. Vollmond (siehe HIMMELSDATEN: Uhrzeit und Zeichen nennen). Neumond = "
             "etwas Neues beginnen, Wunsch formulieren; Vollmond = loslassen, danken. Ein einfaches Ritual in 4–5 Schritten "
             "für zu Hause (Kerze, Papier, ein Glas Wasser – nur was jede hat, nichts Gefährliches), 10 Minuten, warm und "
             "ruhig erklärt. Dazu je Element (Tűz, Föld, Levegő, Víz) ein Satz, worauf man achten kann.")
    elif fmt == "traum":
        a = ("FORMAT: „Álomfejtés“ – deute 2–3 dieser Träume, die Abonnenten geschickt haben (ohne Namen, die Träume nur "
             "kurz zusammenfassen, nicht wörtlich zitieren). Je Traum: die wichtigsten Symbole und was sie bedeuten können, "
             "sanft und positiv, ein Bezug zum heutigen Mond (nur aus den HIMMELSDATEN), ein kleiner Gedanke für den Tag. "
             "Ist ein Traum belastend (Tod, Krankheit, Gewalt), deute ihn besonders behutsam als Wandel und füge einen Satz "
             "hinzu, dass man bei anhaltenden schweren Träumen mit einer Vertrauensperson sprechen kann. Keine Diagnosen.\n"
             f"Träume:\n{eingabe.strip()}")
    else:
        a = ("FORMAT: „Kérdezd Sorayát“ – beantworte 2–4 dieser Fragen von Abonnenten (ohne Namen, Frage kurz "
             "wiedergeben). Je Antwort 3–5 Sätze, ehrlich und warm, astrologisch begründet nur mit den HIMMELSDATEN oder "
             "allgemeinem Wissen über die Zeichen. Keine Vorhersagen zu Gesundheit, Geld oder Schwangerschaft – dann "
             "freundlich erklären, dass die Sterne dazu nichts versprechen.\n"
             f"Fragen:\n{eingabe.strip()}")
    return f"{a}\n\nHIMMELSDATEN und Himmel des Tages:\n{himmel_text}\n\nSchreibe auf Ungarisch."


def schreiben(fmt: str, tag: date | None = None, eingabe: str = "") -> dict:
    if fmt not in FORMATE:
        raise ValueError("Unbekanntes Abo-Format.")
    if fmt in MIT_EINGABE and len(eingabe.strip()) < 20:
        raise ValueError("Bitte zuerst die Träume bzw. Fragen aus den Kommentaren einfügen.")
    tag = tag or himmel.heute()
    info = himmel.aufbereiten(himmel.hole_himmel(tag), tag, SPRACHE)
    d = frage_json(SYSTEM, _auftrag(fmt, tag, eingabe, info), SCHEMA, effort="medium", max_tokens=12000)
    tags = [t if t.startswith("#") else "#" + t for t in (d.get("hashtags") or [])][:3]
    if "#soraya" not in [t.lower() for t in tags]:
        tags = (tags[:2] + ["#soraya"])
    post = {"art": "post", "platform": "facebook", "sprache": SPRACHE, "titel": d.get("titel") or FORMATE[fmt],
            "untertitel": d.get("untertitel") or "", "text": d.get("text") or "", "hashtags": " ".join(tags),
            "skript": {"hook": "", "szenen": [], "einblendungen": [], "schluss": ""}}
    try:
        lektorat.pruefen([post], SPRACHE, himmel.als_text(info))
    except Exception as ex:  # noqa: BLE001 -- ohne Lektorat lieber trotzdem liefern
        print(f"[Abo] Lektorat: {ex}", flush=True)
    stil_pruefung.feinschliff(post, SPRACHE)
    meta = {**himmel.bild_meta(info), "thema": "Abo", "abo_format": fmt, "abo_tag": tag.isoformat(), "etikett": ETIKETT}
    post.pop("_lektorat", None)
    return db.speichere_posts([post], quelle=QUELLE, geplant_fuer=None, meta=meta)[0]


# ---------------------------------------------------------------------------
# Im Hintergrund (ein Beitrag dauert ~1 Min.)
# ---------------------------------------------------------------------------
STAND: dict = {"status": "leer"}


def starten(fmt: str, tag: date | None = None, eingabe: str = "") -> dict:
    if STAND.get("status") == "laeuft":
        return STAND
    if fmt not in FORMATE:
        raise ValueError("Unbekanntes Abo-Format.")
    if fmt in MIT_EINGABE and len(eingabe.strip()) < 20:
        raise ValueError("Bitte zuerst die Träume bzw. Fragen aus den Kommentaren einfügen.")
    STAND.clear()
    STAND.update(status="laeuft", format=fmt, start=time.time())

    def lauf():
        try:
            p = schreiben(fmt, tag, eingabe)
            STAND.update(status="fertig", post_id=p["id"])
        except Exception as ex:  # noqa: BLE001
            STAND.update(status="fehler", fehler=str(ex)[:300])
            print(f"[Abo] FEHLER: {ex}", flush=True)
    threading.Thread(target=lauf, daemon=True).start()
    return STAND


def uebersicht() -> dict:
    return {"faellig": faellig(), "formate": FORMATE, "mit_eingabe": sorted(MIT_EINGABE), "texte": TEXTE,
            "beitraege": db.lade_abo_posts(20), "stand": STAND}
