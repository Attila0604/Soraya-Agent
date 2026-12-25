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

import json
import re
import threading
import time
from datetime import date, datetime, timedelta

import astro_pruefung
import db
import ephemeris
import himmel
import lektorat
import redaktion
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
    "aufruf_traum": (
        "💭 Álomfejtés – most ti jöttök!\n\n"
        "Volt mostanában egy álmod, ami reggel is veled maradt? Írd le ide pár mondatban: mi történt benne, és milyen "
        "érzéssel ébredtél.\n\n"
        "Néhányat kiválasztok, és a következő álomfejtésben – név nélkül – megírom, mit üzenhet. 🌙"),
    "aufruf_frage": (
        "💬 Kérdezd Sorayát!\n\n"
        "Mi foglalkoztat most a leginkább? Szerelem, család, munka vagy egy döntés, amelyet régóta halogatsz? Írd le ide a "
        "kérdésed, és ha szeretnéd, a csillagjegyed is.\n\n"
        "A legszebb kérdésekre a következő előfizetői posztban válaszolok, név nélkül. ✨"),
    "erinnerung": (
        "🌙 Tudtad, hogy előfizetőként még több vár rád?\n\n"
        "Minden vasárnap részletes heti horoszkóp mind a 12 jegynek, havonta álomfejtés és válasz a kérdéseitekre.\n\n"
        "Az „Előfizetés” gombot az oldal tetején találod. 💛"),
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
# Redaktionskalender: feste Termine der naechsten Wochen und ihr Stand
# ---------------------------------------------------------------------------
KALENDER_TAGE = 35
PHASE_NAME = {"new_moon": "Újholdrituálé", "full_moon": "Teliholdrituálé"}


def _mittwoch(jahr: int, monat: int, nr: int) -> date:
    erster = date(jahr, monat, 1)
    return erster + timedelta(days=(2 - erster.weekday()) % 7 + 7 * (nr - 1))


def termine(von: date, bis: date) -> list[dict]:
    """Feste Abo-Termine von..bis: sonntags Woche, am 1. Monat, Neu-/Vollmond Ritual, 2. Mittwoch Traum, 4. Mittwoch Fragen."""
    out, tag = [], von
    while tag <= bis:
        if tag.weekday() == 6:
            montag = tag + timedelta(days=1)
            out.append({"format": "woche", "datum": tag, "name": "Heti horoszkóp",
                        "info": f"Woche {montag.strftime('%d.%m.')}–{(montag + timedelta(days=6)).strftime('%d.%m.')}, alle 12 Zeichen"})
        if tag.day == 1:
            out.append({"format": "monat", "datum": tag, "name": "Havi előrejelzés",
                        "info": f"Monats-Ausblick, Zahl des Monats: {monatszahl(tag.year, tag.month)}"})
        if tag == _mittwoch(tag.year, tag.month, 2):
            out.append({"format": "traum", "datum": tag, "name": "Álomfejtés", "info": "Du fügst 2–3 Träume deiner Abonnenten ein"})
        if tag == _mittwoch(tag.year, tag.month, 4):
            out.append({"format": "frage", "datum": tag, "name": "Kérdezd Sorayát", "info": "Du fügst 2–4 Fragen deiner Abonnenten ein"})
        tag += timedelta(days=1)
    for zeit, phase in ephemeris.mondphasen(ephemeris.lokal(von, "00:00"), ephemeris.lokal(bis + timedelta(days=1), "00:00")):
        out.append({"format": "ritual", "datum": zeit.date(), "name": PHASE_NAME[phase], "phase": phase,
                    "info": f"{'Neumond' if phase == 'new_moon' else 'Vollmond'} um {zeit.strftime('%H:%M')} Uhr"})
    return sorted(out, key=lambda x: (x["datum"], x["format"]))


def kalender(heute: date | None = None, beitraege: list[dict] | None = None) -> list[dict]:
    """Termine mit Stand: gepostet | fertig | faellig | offen. Vergangenes nur, wenn es noch gepostet werden kann
    (Beitrag ist geschrieben, oder Wochenhoroskop bis Dienstag)."""
    heute = heute or himmel.heute()
    beitraege = db.lade_abo_posts(80) if beitraege is None else beitraege
    out = []
    for t in termine(heute - timedelta(days=6), heute + timedelta(days=KALENDER_TAGE)):
        p = next((x for x in beitraege if (x.get("meta") or {}).get("abo_format") == t["format"]
                  and (x.get("meta") or {}).get("abo_tag") == t["datum"].isoformat()), None)
        gepostet = bool(p and p["meta"].get("abo_gepostet"))
        alter = (heute - t["datum"]).days
        if alter > 0 and (gepostet or not (p or (t["format"] == "woche" and alter <= 2))):
            continue
        stand = "gepostet" if gepostet else "fertig" if p else "faellig" if alter >= 0 else "offen"
        out.append({**t, "datum": t["datum"].isoformat(), "stand": stand, "post_id": p["id"] if p else None, "heute": alter >= 0})
    return out


def setze_gepostet(post_id: int, an: bool) -> None:
    p = db.lade_post(post_id)
    if not p or p.get("quelle") != QUELLE:
        raise ValueError("Diesen Abo-Beitrag gibt es nicht.")
    db.setze_meta(post_id, "abo_gepostet", himmel.heute().isoformat() if an else None)


START_SCHRITTE = ("aktiv", "ankuendigung")


def start_stand() -> dict:
    return {k: bool((db.lade_einstellung("abo_start", {}) or {}).get(k)) for k in START_SCHRITTE}


def setze_start(schritt: str, an: bool) -> dict:
    if schritt not in START_SCHRITTE:
        raise ValueError("Unbekannter Schritt.")
    db.setze_einstellung("abo_start", {**start_stand(), schritt: bool(an)})
    return start_stand()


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
SCHEMA_WOCHE = {**SCHEMA, "properties": {**SCHEMA["properties"], "kurz": {"type": "array", "items": {"type": "string"}}},
                "required": [*SCHEMA["required"], "kurz"]}

_WOCHENTAG = ["hétfő", "kedd", "szerda", "csütörtök", "péntek", "szombat", "vasárnap"]


def zeitraum(fmt: str, tag: date) -> tuple[date, date] | None:
    """Welche Tage beschreibt der Beitrag? Woche ab dem naechsten (bzw. laufenden) Montag, ganzer Monat; sonst nur der Tag."""
    if fmt == "woche":
        montag = tag + timedelta(days=1) if tag.weekday() == 6 else tag - timedelta(days=tag.weekday())
        return montag, montag + timedelta(days=6)
    if fmt == "monat":
        erster = tag.replace(day=1)
        return erster, (erster + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    return None


def zeitraum_himmel(von: date, bis: date) -> tuple[str, list[dict]]:
    """Alle Ereignisse des Zeitraums (nachgerechnet) als Text fuer den Auftrag + die Winkel fuer die Pruefung."""
    a, b = ephemeris.lokal(von, "00:00"), ephemeris.lokal(bis + timedelta(days=1), "00:00")
    lang = (bis - von).days > 7
    ereignisse, winkel = ephemeris.ereignisse(a, b), ephemeris.exakte_aspekte(a, b)
    zeilen = []
    for e in ereignisse:
        if lang and (e["art"] == "mond_konj" or (e["art"] == "ingress" and e["planet"] == "Moon")):
            continue                     # im Monat waeren das ueber 20 Zeilen
        zeilen.append((e["zeit"], ephemeris.ereignis_text(e, SPRACHE)))
    for w in winkel:
        zeilen.append((w["zeit"], f"{w['zeit'].strftime('%d.%m. %H:%M')}: {ephemeris.NAMEN['hu'][w['a']]}–{ephemeris.NAMEN['hu'][w['b']]} "
                                  f"{ephemeris.ART_DE[w['aspect']]}"))
    text = "\n".join(f"- {_WOCHENTAG[z.weekday()]} {t}" for z, t in sorted(zeilen, key=lambda x: x[0]))
    gueltig = [{k: w[k] for k in ("a", "b", "aspect")} for w in winkel]
    gueltig += [{"a": "Moon", "b": e["planet"], "aspect": "conjunction"} for e in ereignisse if e["art"] == "mond_konj"]
    return text, gueltig


FORMAT = "Format"


def befunde(post: dict, fmt: str, info: dict, winkel: list[dict] | None = None) -> list[str]:
    """Feste Pruefung (ohne KI), bevor ein bezahlter Beitrag gezeigt wird."""
    text, out = post.get("text") or "", []
    if fmt in ("woche", "monat"):
        fehlt = [z for z in ephemeris.ZEICHEN_NAMEN["hu"] if not re.search(rf"\b{z}\b", text)]
        if fehlt:
            out.append(f"{FORMAT}: diese Sternzeichen fehlen im Text: {', '.join(fehlt)}")
    if fmt == "woche" and len(post.get("_kurz") or []) != 12:
        out.append(f"{FORMAT}: „kurz“ braucht genau 12 Sätze (Kos bis Halak)")
    if len(text) < {"woche": 1500, "monat": 1200}.get(fmt, 500):
        out.append(f"{FORMAT}: Text zu kurz für einen bezahlten Beitrag ({len(text)} Zeichen)")
    if re.search(r"https?://|www\.|Google Play|Regisztráció", text):
        out.append(f"{FORMAT}: Link oder App-Hinweis – der Beitrag ist ein Dankeschön, keine Werbung")
    heikel = sorted({m.group(0).lower() for m in redaktion._HEIKEL.finditer(text)})
    if heikel:
        out.append("Heikle Versprechen: " + ", ".join(heikel))
    pruef = info
    if winkel is not None and info.get("ereignisse"):
        e = info["ereignisse"]
        pruef = {**info, "ereignisse": {**e, "aspekte": list(e.get("aspekte") or []) + winkel}}
    return out + astro_pruefung.befunde(post, pruef, SPRACHE) + stil_pruefung.befunde(post, SPRACHE, mondtag=fmt == "ritual")


def _hart(liste: list[str]) -> bool:
    return any(x.startswith((FORMAT, "Heikle", astro_pruefung.ASTRO)) for x in liste)


def _auftrag(fmt: str, tag: date, eingabe: str, info: dict, ereignis_liste: str = "") -> str:
    himmel_text = himmel.als_text(info)
    if fmt == "woche":
        montag = tag + timedelta(days=1) if tag.weekday() == 6 else tag - timedelta(days=tag.weekday())
        a = (f"FORMAT: Ausführliches Wochenhoroskop für die Woche ab {montag.isoformat()} (Montag) für ALLE 12 Zeichen in der "
             "Reihenfolge Kos bis Halak. Zuerst 2–3 Sätze, was diese Woche am Himmel passiert (aus den HIMMELSDATEN, mit "
             "Wochentag). Dann je Zeichen ein eigener Absatz „♈ Kos – …“ mit 3–4 Sätzen: Stimmung der Woche, ein konkreter "
             "Tipp, der beste Tag (z. B. wenn der Mond in ein passendes Zeichen wechselt). Jedes Zeichen anders. Titel "
             "„Heti horoszkóp“, Unterzeile = Datum der Woche auf Ungarisch (z. B. „December 28. – január 3.“). Zusätzlich "
             "„kurz“: genau 12 Sätze (Kos bis Halak, ohne den Zeichen-Namen, je höchstens 85 Zeichen) für die Bilder – "
             "die wichtigste Botschaft der Woche, passend zum langen Text.")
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
    extra = f"\n\nHIMMELSDATEN DES GANZEN ZEITRAUMS (exakt, Ortszeit Budapest):\n{ereignis_liste}" if ereignis_liste else ""
    return f"{a}\n\nHIMMELSDATEN und Himmel des Tages:\n{himmel_text}{extra}\n\nSchreibe auf Ungarisch."


def schreiben(fmt: str, tag: date | None = None, eingabe: str = "") -> dict:
    if fmt not in FORMATE:
        raise ValueError("Unbekanntes Abo-Format.")
    if fmt in MIT_EINGABE and len(eingabe.strip()) < 20:
        raise ValueError("Bitte zuerst die Träume bzw. Fragen aus den Kommentaren einfügen.")
    tag = tag or himmel.heute()
    info = himmel.aufbereiten(himmel.hole_himmel(tag), tag, SPRACHE)
    raum = zeitraum(fmt, tag)
    liste, winkel = zeitraum_himmel(*raum) if raum else ("", None)
    auftrag, schema = _auftrag(fmt, tag, eingabe, info, liste), SCHEMA_WOCHE if fmt == "woche" else SCHEMA
    fakten = himmel.als_text(info) + (f"\n\nGANZER ZEITRAUM:\n{liste}" if liste else "")
    d = frage_json(SYSTEM, auftrag, schema, effort="medium", max_tokens=12000)
    post = _post(d, fmt)
    mangel = befunde(post, fmt, info, winkel)
    if _hart(mangel):                    # bezahlter Beitrag: einmal gezielt verbessern lassen
        d = frage_json(SYSTEM, f"{auftrag}\n\nDEIN ENTWURF:\n{json.dumps(d, ensure_ascii=False)}\n\nKorrigiere genau diese Punkte, "
                       "der Rest bleibt gleich:\n- " + "\n- ".join(mangel), schema, effort="medium", max_tokens=12000)
        post = _post(d, fmt)
    try:
        lektorat.pruefen([post], SPRACHE, fakten)
    except Exception as ex:  # noqa: BLE001 -- ohne Lektorat lieber trotzdem liefern
        print(f"[Abo] Lektorat: {ex}", flush=True)
    stil_pruefung.feinschliff(post, SPRACHE)
    kurz = post.get("_kurz") or []
    meta = {**himmel.bild_meta(info), "thema": "Abo", "abo_format": fmt, "abo_tag": tag.isoformat(), "etikett": ETIKETT,
            "pruefung": [x for x in befunde(post, fmt, info, winkel) if _hart([x])]}
    if len(kurz) == 12:
        meta["abo_zeichen"] = [stil_pruefung.feinschliff({"text": str(x).strip()}, SPRACHE)["text"] for x in kurz]
    if fmt == "monat":
        meta["abo_zahl"] = monatszahl(tag.year, tag.month)
    if fmt == "ritual":
        phase = next((t["phase"] for t in termine(tag, tag) if t["format"] == "ritual"), None)
        if phase:
            meta["abo_phase"] = phase
    for k in [k for k in post if k.startswith("_")]:
        post.pop(k)
    return db.speichere_posts([post], quelle=QUELLE, geplant_fuer=None, meta=meta)[0]


def _post(d: dict, fmt: str) -> dict:
    tags = [t if t.startswith("#") else "#" + t for t in (d.get("hashtags") or [])][:3]
    if "#soraya" not in [t.lower() for t in tags]:
        tags = (tags[:2] + ["#soraya"])
    return {"art": "post", "platform": "facebook", "sprache": SPRACHE, "titel": d.get("titel") or FORMATE[fmt],
            "untertitel": d.get("untertitel") or "", "text": d.get("text") or "", "hashtags": " ".join(tags),
            "skript": {"hook": "", "szenen": [], "einblendungen": [], "schluss": ""}, "_kurz": d.get("kurz") or []}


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
    STAND.update(status="laeuft", format=fmt, datum=(tag or himmel.heute()).isoformat(), start=time.time())

    def lauf():
        try:
            p = schreiben(fmt, tag, eingabe)
            STAND.update(status="fertig", post_id=p["id"])
        except Exception as ex:  # noqa: BLE001
            STAND.update(status="fehler", fehler=str(ex)[:300])
            print(f"[Abo] FEHLER: {ex}", flush=True)
    threading.Thread(target=lauf, daemon=True).start()
    return STAND


def ankuendigung_bild(story: bool = False) -> bytes:
    """Bild zur Ankuendigung (oeffentlicher Beitrag / Story), ohne KI."""
    import abo_bild
    import medien
    return medien.als_bytes(abo_bild.bild({"id": 77, "titel": "Mostantól előfizethetsz", "untertitel": "Heti horoszkóp, rituálék, álomfejtés",
                                           "meta": {"abo_format": "start", "etikett": "Soraya-előfizetés"}}, story))


def uebersicht() -> dict:
    beitraege = db.lade_abo_posts(80)
    plan = kalender(beitraege=beitraege)
    monat = himmel.heute().isoformat()[:7]
    return {"faellig": [{"format": k["format"], "name": k["name"], "datum": k["datum"], "stand": k["stand"], "post_id": k["post_id"],
                         "grund": k["info"]} for k in plan if k["heute"]],
            "kalender": plan, "formate": FORMATE, "mit_eingabe": sorted(MIT_EINGABE), "texte": TEXTE, "start": start_stand(),
            "monat": {"gepostet": sum(str(p["meta"].get("abo_gepostet") or "")[:7] == monat for p in beitraege)},
            "beitraege": [{**p, "bilder": 5 if len((p["meta"] or {}).get("abo_zeichen") or []) == 12 else 1} for p in beitraege],
            "stand": STAND}
