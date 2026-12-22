"""
Tagesplan aus dem Himmel
Jeden Morgen erstellt der Agent aus den echten Himmelsdaten (Mondphase,
Mondzeichen, Neu-/Vollmond, rueckläufige Planeten) die Posts des Tages,
pro Sprache: 1 Feed-Post, 2 Reels mit Skript (verschiedene Blickwinkel), 1 Story --
alles aus EINEM Claude-Aufruf je Sprache.

Ob er jeden Morgen automatisch laeuft, schaltest du im Dashboard (Standard: aus).

Railway-Variablen (alle optional):
  TAGESPLAN_AUTO      "0" = Automatik ganz gesperrt (auch der Schalter wirkt dann nicht)
  TAGESPLAN_SPRACHEN  Standard "de,en,hu,it"
  TAGESPLAN_STUNDE    ab dieser Stunde (Wiener Zeit) wird erstellt, Standard 6
"""

import copy
import json
import os
import random
import re
import threading
import time
from datetime import date, timedelta

import db
import himmel
import astro_pruefung
import ephemeris
import format_pruefung
import hagyomany
import stil_pruefung
import themen
import lektorat
import redaktion
import symbole
from claude import frage_json
from sprachen import APP_HINWEIS, LINK_IN_BIO, SPRACHEN, norm, sprach_anweisung

SYSTEM_PROMPT = """Du schreibst die Posts des Tages für die App "Soraya Luxury Astrology Guide" (persönliches
Tageshoroskop aus dem eigenen Geburtshoroskop, Partner-Vergleich in Prozent, Astro-Chat; ohne Konto zeigt Soraya
sofort Sonnen- und Mondzeichen).

Schreib wie eine warmherzige, kluge Freundin, die sich mit Astrologie auskennt und sie einfach erklärt.
Lieber schlicht und richtig als kunstvoll. Weniger Regeln, dafür jede ernst nehmen.

DAS WICHTIGSTE – in dieser Reihenfolge (widerspricht sich etwas, gilt das Obere):
1. WAHR. Nur die gelieferten Himmelsdaten. Nichts erfinden: keine Aspekte, Ereignisse, Daten, Zahlen, Zitate,
   Studien. Wo der Mond heute steht, steht in den Daten (ein Voll- oder Neumond kann in einem anderen Zeichen sein
   als der Mond heute).
2. LOGISCH. Jeder Satz folgt aus dem vorigen und passt zum Rest. Der Grund aus dem Himmel passt wirklich zur
   Aussage (Mond = Gefühle und Zuhause, Sonne = Kraft und das, was man zeigt, Merkur = Gespräche und Denken,
   Venus = Liebe, Schönheit, Genuss, Mars = Mut und Tatkraft, Jupiter = Glück und Wachstum, Saturn = Geduld
   und Struktur). Der Hook verspricht nur, was der Text einlöst (sagt er „3 Dinge“, kommen genau 3). Kein
   Widerspruch zur Uhrzeit, zum Wochentag oder zwischen zwei Sätzen. Eine Anrede durchhalten: ein Zeichen = „du“,
   mehrere Zeichen zusammen = „ihr“.
3. NATÜRLICHE SPRACHE. In der Zielsprache gedacht, nie übersetzt – so, wie eine Muttersprachlerin es einer Freundin
   schreibt: gebräuchliche Wörter, kurze Sätze, fehlerfreie Grammatik. Keine poetischen Füllwörter, keine
   erfundenen Wörter, keine Anglizismen, keine Floskeln („die Sterne stehen gut“, „magische Energie“). Klingt ein
   Satz beim lauten Lesen seltsam, schreib ihn einfacher.
4. VERSTÄNDLICH OHNE VORWISSEN. Keine Fachwörter (Quadrat, Trigon, Sextil, Opposition, Konjunktion, Aspekt,
   Transit). Die Begründung bleibt, aber in Alltagsworten: welcher Himmelskörper, wofür er steht, was er heute tut
   („Der Mond – deine Gefühle – zieht heute in dein Zeichen: du spürst klarer, was du willst“).
5. POSITIV UND KONKRET. Soraya macht Mut, sie kritisiert nie und macht keine Angst. Jede Botschaft sagt, was heute
   gut wird, und gibt einen kleinen, konkreten Tipp für heute („Schreib heute die Nachricht, die du aufschiebst“).
   Eine Schwierigkeit nur zusammen mit ihrer Lösung. Keine Heils-, Geld- oder Gesundheitsversprechen.
   Viele Leserinnen haben es in der dunklen Jahreszeit schwer: Spannung darf sein, aber jedes Ende macht Hoffnung.

WAS WIRKT (die erfolgreichsten Posts: „Rák, te mindenkinek megérzed a szívét. Egyet kivéve.“ → im Video „a sajátodat“,
30.000 Aufrufe; „Ikrek, naponta tucatnyi üzenetet írsz. Azt az egyet mégsem.“)
- Erst eine Beobachtung, die ins Schwarze trifft (typisches Verhalten des Zeichens), dann ein Bruch / Rätsel
  („Egyet kivéve.“, „Azt az egyet mégsem.“). Die Auflösung kommt erst in der letzten Einblendung des Videos – die
  Bildunterschrift verrät sie nie.
- Konkrete Alltagsbilder statt allgemeiner Wörter: ein Kabát, frisches Brot, ein gedeckter Tisch, ein Blick, ein
  Wochenende. Vorhersagen konkret und abends überprüfbar („egy hirtelen ötlet, egy hívás“), nie ein sicheres Versprechen.
- Nie Floskeln wie „ma egy apró öröm vár“, „ma ragyogsz“, „ma bátrabban döntesz“, „figyelj a szíved hangjára“, und keine
  sinnlosen Mini-Rituale („nézz ki az ablakon“, „igyál egy pohár vizet“, „vegyél három mély levegőt“).

FORM
- Der Hook ist die erste Zeile und steht allein: höchstens 12 Wörter und 100 Zeichen, er sagt schon etwas
  (keine leere Ankündigung wie „Das ist für euch“, „Ma este nektek szól ez“).
- Danach kurze Absätze mit 1–2 Sätzen, getrennt durch eine Leerzeile („\n\n“). Höchstens 2 Emojis.
- Ein Eintrag – ein Gedanke. Lieber kürzer und klar als voll.
- Feed-Post und Reel-Texte enden mit GENAU EINER echten Frage (eigener Absatz), die zu einer kleinen eigenen Antwort
  einlädt („Te mit adsz túl olcsón?“, „Mibe kezdenél bele ma, ha nem kellene tökéletesnek lennie?“) – positiv, ohne
  private Details (keine Namen, Krankheit, Streit). Nie Köder wie „Írj egy ❤️-t“, „Küldj egy ✨-t“, „Jelöld meg…“
  (Facebook bestraft das). Geht es um EIN Zeichen, nie „Melyik jegy vagy?“. In jedem Eintrag eine andere.
- Keine Links, keine @-Erwähnungen, keine Prozentzahlen.

DIE EINTRÄGE – liefere genau vier Einträge, in dieser Reihenfolge:
1. art "post", platform "instagram" – Feed-Post. "text": Hook, 2–3 kurze Absätze (40-90 Wörter), ein kurzer, weiser
   Satz zum Teilen („A legszebb dolgok sosem voltak hibátlanok.“), die Frage{cta_regel} "folien": genau 3 Karussell-Folien ("titel"
   höchstens 6 Wörter, "text" höchstens 14 Wörter, jede allein verständlich; die letzte macht neugierig auf das
   persönliche Horoskop). "bild_punkte": nur wenn der Post eine Liste ist, bis zu 3 Punkte (je höchstens 5 Wörter);
   beim Format „Mitmachen“ 2–3 Antwortmöglichkeiten (stehen im Bild als A/B/C, die Frage fragt dann nach dem
   Buchstaben); sonst [].
2. art "reel", platform "tiktok" – erstes Reel (Text-Video, 12–18 Sekunden).
   "skript"."hook" (höchstens 8 Wörter): nennt ein Sternzeichen beim Namen und öffnet eine Neugier-Lücke – mit
   einer Zahl („Oroszlán, ma 3 jel kedvez neked“), einer Frage oder einem Geheimnis. Nie eine fertige
   Alltags-Aussage, die schon alles verrät („Kos, ma korábban ébredsz“ – 450 statt 55.000 Aufrufe).
   "einblendungen": 3 Texte (je höchstens 8 Wörter), die das Versprechen einlösen; die erste nennt den Grund aus
   dem Himmel in Alltagsworten, die nächsten sind konkrete Tipps für heute. Verspricht der Hook eine Zahl („3 jel“),
   stehen die Dinge nummeriert da („1. …“, „2. …“, „3. …“).
   "szenen": 3 kurze Bild-Ideen. "schluss": ein kurzer Satz, der neugierig auf das persönliche Horoskop macht
   (ohne „{link_in_bio}“ oder andere Link-Hinweise).
   "text": Bildunterschrift (40-80 Wörter): Hook, 2–3 kurze Absätze, die etwas mehr erzählen als das Video, die Frage.
3. art "story", platform "instagram" – Story: ein Satz zur Tagesenergie plus eine Frage, höchstens 20 Wörter.
   "bild_punkte": genau 2 Antwort-Knöpfe, je höchstens 3 Wörter mit einem Emoji vorne („🔥 Ja, total“, „🌙 Eher nicht“).
4. art "reel", platform "tiktok" – ZWEITES Reel: ein anderer Blickwinkel als das erste. Steht im Auftrag ein
   „FORMAT DES ZWEITEN REELS HEUTE“, gilt dieses Format. Sonst ein Drei-Zeichen-Check: Hook „Name, Name, Name:
   Aussage“ (höchstens 8 Wörter, z. B. „Stier, Waage, Krebs: heute dreht sich alles ums Geld“), "titel" = die drei
   Namen, genau 3 Einblendungen „Name: …“ (je höchstens 8 Wörter), jedes Zeichen mit seinem echten Grund aus den
   Daten. "text" (35-70 Wörter): Hook, je Zeichen ein kurzer Absatz, dann die Frage „Welches Zeichen bist du?“
   (freundlich umformuliert erlaubt). "szenen" 2–3 Bild-Ideen, "schluss" kurz ohne Link-Hinweis.

FÜR JEDEN EINTRAG
- "titel" höchstens 6 Wörter, "untertitel" höchstens 8 Wörter (ergänzt den Titel, wiederholt ihn nicht) – ohne
  Hashtags und Emojis.
- "hashtags": 3–5 echte Hashtags in der Sprache des Posts, die Menschen wirklich suchen (Story 2–3), die wichtigsten
  zuerst, immer mit #soraya – keine erfundenen Wortketten, keine Plattform-Tags (#tiktok…), #holdfázis nur, wenn es
  um eine Mondphase geht.
- "motiv": ein Symbol aus der Liste im Auftrag, jeder Eintrag ein anderes.
- "fb_beschreibung": Facebook-Text, HÖCHSTENS 200 Zeichen inkl. 3–5 Hashtags mit #soraya. "musik_tipp": Suchbegriff
  für die Facebook-Musik („winter tale“). Story: beide "".
- Zielgruppen-Profil und gut angekommene Beispiele im Auftrag: Thema und Ton aufgreifen, nicht wörtlich zitieren
  und nicht kopieren.
- Bei "post" und "story" bleibt "skript" leer (hook "", szenen [], einblendungen [], schluss ""). Bei "reel" und
  "story" ist "folien" [].

BEVOR DU ANTWORTEST: Lies jeden Eintrag einmal wie eine Leserin ohne Astrologie-Wissen. Stimmt jede Aussage mit den
Daten? Passt der Grund zur Aussage? Löst der Text den Hook ein? Klingt jeder Satz natürlich? Wenn nicht: einfacher
schreiben."""

_SKRIPT = {
    "type": "object",
    "properties": {
        "hook": {"type": "string"},
        "szenen": {"type": "array", "items": {"type": "string"}},
        "einblendungen": {"type": "array", "items": {"type": "string"}},
        "schluss": {"type": "string"},
    },
    "required": ["hook", "szenen", "einblendungen", "schluss"],
    "additionalProperties": False,
}
SCHEMA = {
    "type": "object",
    "properties": {
        "thema": {"type": "string"},
        "posts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "art": {"type": "string", "enum": ["post", "reel", "story"]},
                    "platform": {"type": "string", "enum": ["instagram", "tiktok", "facebook"]},
                    "titel": {"type": "string"},
                    "untertitel": {"type": "string"},
                    "text": {"type": "string"},
                    "hashtags": {"type": "array", "items": {"type": "string"}},
                    "bild_punkte": {"type": "array", "items": {"type": "string"}},
                    "skript": _SKRIPT,
                    "folien": {"type": "array", "items": {
                        "type": "object",
                        "properties": {"titel": {"type": "string"}, "text": {"type": "string"}},
                        "required": ["titel", "text"], "additionalProperties": False}},
                    "motiv": {"type": "string", "enum": list(symbole.MOTIVE)},
                    "fb_beschreibung": {"type": "string"},
                    "musik_tipp": {"type": "string"},
                },
                "required": ["art", "platform", "titel", "untertitel", "text", "hashtags", "bild_punkte", "skript",
                             "folien", "motiv", "fb_beschreibung", "musik_tipp"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["thema", "posts"],
    "additionalProperties": False,
}


def sprachen() -> list[str]:
    """Sprachen des Tagesplans: Auswahl im Dashboard, sonst TAGESPLAN_SPRACHEN, sonst alle."""
    try:
        gewaehlt = db.lade_einstellung("tagesplan_sprachen", None)
    except Exception:
        gewaehlt = None
    if gewaehlt:
        return [s for s in SPRACHEN if s in gewaehlt] or ["de"]
    roh = os.environ.get("TAGESPLAN_SPRACHEN") or ",".join(SPRACHEN)
    gewaehlt = [norm(s) for s in roh.split(",") if s.strip()]
    return [s for s in SPRACHEN if s in gewaehlt] or ["de"]


def gesperrt() -> bool:
    """TAGESPLAN_AUTO=0 in Railway sperrt die Automatik unabhaengig vom Schalter."""
    return (os.environ.get("TAGESPLAN_AUTO") or "").strip() == "0"


def automatisch() -> bool:
    """Schalter im Dashboard (Standard: aus). Bei einem Datenbankfehler lieber nichts erstellen."""
    if gesperrt():
        return False
    try:
        return bool(db.lade_einstellung("tagesplan_auto", False))
    except Exception as e:
        print(f"[Tagesplan] Schalter nicht lesbar, Automatik bleibt aus: {e}", flush=True)
        return False


def sprachen_setzen(liste: list[str]) -> list[str]:
    gewaehlt = [s for s in SPRACHEN if s in {str(x).strip().lower()[:2] for x in liste}]   # Unbekanntes ignorieren
    if not gewaehlt:
        raise ValueError("Mindestens eine Sprache wählen.")
    db.setze_einstellung("tagesplan_sprachen", gewaehlt)
    return sprachen()


def nur_ungarisch_einmal() -> bool:
    """Wunsch Attila 22.12.: nur noch Ungarisch (die anderen Sprachen bringen gerade nichts, kosten aber KI-Aufrufe).
    Genau einmal setzen -- danach gilt wieder allein die Auswahl im Dashboard."""
    if db.lade_einstellung("nur_ungarisch_2212", None):
        return False
    sprachen_setzen(["hu"])
    db.setze_einstellung("nur_ungarisch_2212", {"gesetzt": himmel.heute().isoformat()})
    return True


def automatik_setzen(an: bool) -> bool:
    db.setze_einstellung("tagesplan_auto", bool(an))
    return automatisch()


def startstunde() -> int:
    try:
        return max(0, min(23, int(os.environ.get("TAGESPLAN_STUNDE") or 6)))
    except ValueError:
        return 6


# Recherche-Land -> Sprache der Posts (welches Profil passt zu welcher Sprache)
LAND_SPRACHE = {"at": "de", "de": "de", "ch": "de", "hu": "hu", "it": "it", "uk": "en", "us": "en"}


def zielgruppen_je_sprache(zeilen: list[dict] | None = None) -> dict:
    """Welches Profil der Tagesplan je Sprache nutzt: markierte Profile (passendes Land
    zuerst, sonst das neueste markierte). Ist keines markiert, je Sprache automatisch:
    passendes Land, sonst ein Profil ohne Land, sonst keines -- so schreibt z. B. Englisch
    nicht fuer ein ungarisches Profil, nur weil es kein englisches gibt.
    Antwort: {sprache: {"id", "bereich", "automatisch"}} -- leer, wenn es keine Profile gibt."""
    if zeilen is None:
        zeilen = db.lade_zielgruppen(limit=50)
    markiert = [z for z in zeilen if z.get("im_tagesplan")]
    kandidaten = markiert or zeilen
    auswahl = {}
    for s in SPRACHEN:
        passend = [z for z in kandidaten if LAND_SPRACHE.get(z.get("land") or "") == s]
        ohne_land = [] if markiert else [z for z in kandidaten if not z.get("land")]
        z = (passend or ohne_land or (kandidaten if markiert else []) or [None])[0]
        if z:
            auswahl[s] = {"id": z["id"], "bereich": z["bereich"], "automatisch": not markiert}
    return auswahl


def _punkte(werte, n: int) -> str:
    if isinstance(werte, str):
        werte = [werte]
    werte = [str(w).strip() for w in (werte or []) if str(w).strip()][:n]
    return "; ".join(w[:160] for w in werte)


def zielgruppen_text(zeile: dict | None) -> str:
    """Kurzfassung eines Profils fuer den Prompt (nur das, was beim Schreiben hilft)."""
    if not zeile:
        return ""
    p = zeile.get("profil") or {}
    teile = [
        ("Wer sie sind", (p.get("wer_sind_sie") or "").strip()[:400]),
        ("Was sie beschäftigt", _punkte(p.get("beschaeftigt_sie") or p.get("beschäftigt_sie"), 4)),
        ("Ihre Worte", _punkte(p.get("sprache"), 6)),
        ("Was sie sich wünschen", _punkte(p.get("wuensche"), 3)),
        ("Worauf achten", _punkte(p.get("worauf_achten"), 3)),
    ]
    zeilen = [f"- {k}: {v}" for k, v in teile if v]
    if not zeilen:
        return ""
    return f"Zielgruppe (Recherche „{zeile.get('bereich')}“):\n" + "\n".join(zeilen)


# Erzaehlform des Tages: damit sich jeder Tag anders anfuehlt (Feed-Post und erstes Reel; der Rest frei)
ERZAEHLFORMEN = [
    ("geschichte", "Mini-Geschichte: eine kleine Szene mit einer Frau (ohne Namen) in einem konkreten Moment – "
                   "das Handy in der Hand, der Tee wird kalt –, dann die Wendung, die der Himmel heute bringt."),
    ("brief", "Brief an dich: wie eine kurze, warme Nachricht an eine Freundin („Liebe Waage, …“ oder „Du, …“), "
              "persönlich und leise."),
    ("bild", "Ein starkes Bild: eine einzige Metapher, die den ganzen Text trägt (z. B. der Mond als Lichtschalter, "
             "die Woche als offenes Fenster) – überraschend, nicht kitschig."),
    ("fakt", "Überraschender Fakt: ein echtes, wenig bekanntes Detail über Mond, Planeten oder Sternzeichen (nur "
             "Gesichertes, nichts erfinden) – und was es heute für dich bedeutet."),
    ("erlaubnis", "Erlaubnis: „Du darfst heute …“ – kleine, befreiende Erlaubnisse, die gut tun."),
    ("gegensatz", "Gegensatz: „Nicht … – sondern …“: ein verbreiteter Gedanke wird sanft umgedreht."),
    ("sinne", "Mit allen Sinnen: Licht, Duft, Stoff, Geräusch – der Text lässt den Moment fühlen, bevor er etwas erklärt."),
]


def erzaehlform(tag: date, sprache: str) -> tuple[str, str]:
    return random.Random(f"form-{tag.isoformat()}-{sprache}").choice(ERZAEHLFORMEN)


# Lebensthema des Tages: zwei verschiedene je Tag (Feed + 1. Reel / Story + 2. Reel), rotiert ueber zwei Wochen,
# damit nicht jeden Abend wieder "loslassen" oder "endlich sagen, was du fuehlst" kommt
LEBENSTHEMEN = [
    "Geld und Wert: was du dir gönnst, was du verlangst, was dir etwas wert ist",
    "Freundinnen: eine alte Freundschaft, eine Nachricht, die fällt, wer dich wirklich kennt",
    "Familie: Mutter, Schwester, Kinder, gemeinsames Lachen, Wärme am Familientisch",
    "Arbeit und Berufung: ein gelungenes Projekt, Anerkennung, ein guter Einfall, Freude an dem, was du kannst",
    "Körper und Rhythmus: guter Schlaf, Bewegung, Genuss, neue Energie – freundlich, ohne Heilversprechen",
    "Zuhause: ein Lieblingsplatz, Kerzenlicht, schön machen, sich geborgen fühlen",
    "Flirten und Verliebtsein: Blicke, Nachrichten, Herzklopfen, ein erstes Treffen",
    "Lange Partnerschaft: Alltag zu zweit, kleine Gesten, Zärtlichkeit, gemeinsam lachen",
    "Mut und Neuanfang: etwas zum ersten Mal tun, eine Entscheidung, ein Ja",
    "Kreativität und Freude: spielen, gestalten, tanzen, etwas nur für dich",
    "Schöne Erinnerungen: ein Lied, ein Duft, ein Foto, das ein Lächeln bringt",
    "Selbstliebe: Zeit nur für dich, dich selbst feiern, deinen Wert spüren",
    "Intuition und Träume: Bauchgefühl, Zeichen im Alltag, ein Traum, der nachklingt",
    "Reisen und Weite: Fernweh, ein Spaziergang, ein neuer Weg, raus aus der Routine",
]


WOCHENENDE_THEMA = ("Freier Tag und Muße: ausschlafen, langsames Frühstück, Zeit mit Liebsten, ein Spaziergang, "
                    "Kraft sammeln für die neue Woche")
# in DE/AT/HU/IT (fast) ueberall frei
FEIERTAGE_FEST = {(1, 1), (1, 6), (5, 1), (8, 15), (11, 1), (12, 25), (12, 26)}


def _ostersonntag(jahr: int) -> date:
    a, b, c = jahr % 19, jahr // 100, jahr % 100
    d, e = b // 4, b % 4
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 19 * l) // 433
    monat = (h + l - 7 * m + 90) // 25
    return date(jahr, monat, (h + l - 7 * m + 33 * monat + 19) % 32)


WOCHENTAGE_NAME = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]


def frei(tag: date) -> bool:
    """Samstag, Sonntag oder ein Feiertag: die meisten Leserinnen arbeiten heute nicht."""
    if tag.weekday() >= 5 or (tag.month, tag.day) in FEIERTAGE_FEST:
        return True
    ostern = _ostersonntag(tag.year)
    return (tag - ostern).days in (1, 39, 50)          # Ostermontag, Christi Himmelfahrt, Pfingstmontag


def lebensthemen(tag: date, sprache: str) -> tuple[str, str]:
    import zlib
    n = len(LEBENSTHEMEN)
    i = (tag.toordinal() + zlib.crc32(sprache.encode())) % n
    themen = [LEBENSTHEMEN[i], LEBENSTHEMEN[(i + 5) % n]]
    if frei(tag):        # am freien Tag keine Arbeits-Szenen
        themen = [WOCHENENDE_THEMA if t.startswith("Arbeit") else t for t in themen]
    return themen[0], themen[1]


def tag_text(tag: date) -> str:
    name = WOCHENTAGE_NAME[tag.weekday()]
    if frei(tag):
        return (f"Heute ist {name} – ein freier Tag für die meisten: keine Szenen aus Büro, Arbeit, Chefin oder Kollegen; "
                "lieber Zeit für sich, Familie, Freundinnen, Natur, Genuss und Ruhe.")
    if tag.weekday() == 4:
        return f"Heute ist {name}: das Wochenende beginnt – Vorfreude, loslassen, was die Woche schwer gemacht hat."
    return f"Heute ist {name}."


def botschaften_text(sprache: str) -> str:
    """Hooks und Kernsaetze der letzten Tage -- heute ein anderes Thema, nicht dieselbe Botschaft in neuen Worten."""
    try:
        zeilen = db.letzte_texte(sprache, 4)
    except Exception:  # noqa: BLE001
        return ""
    saetze = []
    for z in zeilen:
        sk = z.get("skript") or {}
        for t in [sk.get("hook"), *(sk.get("einblendungen") or [])[-1:], z.get("titel")]:
            t = str(t or "").strip()
            if t and t not in saetze:
                saetze.append(t)
    if not saetze:
        return ""
    return ("Botschaften der letzten Tage (Hooks, Pointen, Überschriften) – heute ein ANDERES Thema und eine andere "
            "Botschaft, nicht dasselbe in neuen Worten (z. B. nicht schon wieder „endlich sagen, was du fühlst“ oder "
            "„etwas loslassen“, wenn das schon dran war):\n" + "\n".join(f"- {t}" for t in saetze[:24]))


# Lebensphasen der Leserinnen: jeden Tag zwei im Wechsel (Feed + 1. Reel / Story + 2. Reel)
LEBENSPHASEN = [
    ("20er", "Anfang 20 bis Anfang 30: Dating und erste große Liebe, Selbstfindung, Studium oder Berufsstart, Freundinnen, "
             "der Druck, schon alles wissen zu müssen"),
    ("30er", "Mitte 30: Partnerschaft oder bewusst allein, Familie gründen oder nicht, Karriere und Balance, "
             "Selbstwert, wenig Zeit für sich"),
    ("40er", "Um die 40 und darüber: Neuanfang, Loslassen, Trennung oder neue Liebe, Kinder werden selbstständig, "
             "endlich die eigenen Wünsche ernst nehmen"),
    ("50plus", "50 und älter: Gelassenheit und Lebenserfahrung, neue Freiheit, Zeit für sich, Veränderungen des Körpers "
               "feinfühlig, Enkel, Freundschaften, späte Liebe"),
]


def lebensphasen(tag: date, reif: bool = False) -> tuple[tuple[str, str], tuple[str, str]]:
    """Zwei Lebensphasen fuer den Tag. reif: nur 40er/50plus (z. B. wenn die Sprache nur auf Facebook laeuft)."""
    if reif:
        a, b = LEBENSPHASEN[2], LEBENSPHASEN[3]
        return (a, b) if tag.toordinal() % 2 == 0 else (b, a)
    i = tag.toordinal() % len(LEBENSPHASEN)
    return LEBENSPHASEN[i], LEBENSPHASEN[(i + 2) % len(LEBENSPHASEN)]


# Wer auf welcher Plattform liest (aus den Kommentaren und Zahlen von Attilas Konten)
PUBLIKUM = {
    "facebook": "Facebook: vor allem Frauen zwischen etwa 45 und 70 – lebenserfahren, warmherzig, spirituell offen, "
                "kommentieren gern mit ihrem Sternzeichen. Themen: Partnerschaft nach vielen Jahren oder späte Liebe, "
                "Kinder und Enkel, Freundinnen, Dankbarkeit, innere Ruhe, Loslassen, gesunder Rhythmus (ohne "
                "Heilversprechen). Ruhige, würdevolle Sprache, keine Jugendsprache, kein „POV“, keine Anglizismen.",
    "tiktok": "TikTok: vor allem junge Frauen (etwa 18–35) – schnell, direkt, nahbar, gern ein Alltags-Moment zum "
              "Wiedererkennen (Dating, Freundschaft, Selbstwert, Neuanfang).",
    "instagram": "Instagram: Frauen etwa 25–45 – ästhetisch, nachdenklich, speichern gern Rituale und Erklärungen.",
    "pinterest": "Pinterest: Frauen, die nach Ritualen, Ideen und Sternzeichen-Wissen suchen und sie sich merken.",
    "linkedin": "LinkedIn: berufliches Umfeld – sachlich, klug, ohne Esoterik-Klischees.",
}


def publikum_fuer(sprache: str) -> list[str]:
    """Auf welchen eingeschalteten Plattformen diese Sprache heute gepostet wird (aus den Posten-Einstellungen)."""
    try:
        import posten
        e = posten.einstellungen()
    except Exception:  # noqa: BLE001 -- ohne Einstellungen: keine eigene Ansprache
        return []
    pls = [p for p, an in (e.get("plattformen") or {}).items() if an]
    tag = himmel.heute()
    return [p for p in pls if any(posten.sprache_fuer(tag, a, e, p) == sprache for a in posten.ARTEN)]


# erlaubte Endungen nach dem Zeichennamen (Ungarisch: Mérlegek, Bikának, Rákok ...; sonst Plural/Genitiv)
_ENDUNG = r"(?:ok|ek|ök|ak|nak|nek|knak|knek|ként|ban|ben|ra|re|hoz|hez|höz|on|en|ön|t|ot|et|öt|at|é|ék|s|'s|’s|e|i|n)?"


def zeichen_im_text(text: str) -> set[int]:
    """Welche Sternzeichen (Index 0-11) ein Text beim Namen nennt -- in allen vier Sprachen."""
    import re as _re
    import medien
    klein = str(text or "").lower()
    gefunden = set()
    lang = {"a": "á", "e": "é", "o": "ó", "ö": "ő"}          # Ungarisch: Bika -> Bikának, Skorpió bleibt
    for i, namen in enumerate(medien.ZEICHEN_NAMEN):
        namen = set(namen) | {n[:-1] + lang[n[-1]] for n in namen if n[-1] in lang}
        if any(_re.search(rf"(?<![\w]){_re.escape(n)}{_ENDUNG}(?![\w])", klein) for n in namen):
            gefunden.add(i)
    return gefunden


def zeichen_rotation(sprache: str) -> tuple[list[int], list[int]]:
    """(zuletzt im Mittelpunkt, laenger nicht dran) -- damit nicht jeden Tag dieselben Zeichen kommen."""
    try:
        zeilen = db.letzte_texte(sprache, 5)          # Auftrag 09.12.: ein Zeichen hoechstens alle 5 Tage im Mittelpunkt
    except Exception:  # noqa: BLE001
        return [], []
    zuletzt: dict[int, int] = {}                     # Zeichen -> wie oft in den letzten Tagen
    for z in zeilen:
        sk = z.get("skript") or {}
        teile = [z.get("titel"), (z.get("text") or "").split("\n")[0], sk.get("hook")] + list(sk.get("einblendungen") or [])
        for i in zeichen_im_text(" | ".join(str(t or "") for t in teile)):
            zuletzt[i] = zuletzt.get(i, 0) + 1
    oft = sorted(zuletzt, key=lambda i: -zuletzt[i])
    frei = [i for i in range(12) if i not in zuletzt]
    return oft, frei


def dreier_gestern_text(sprache: str, tag: date) -> str:
    if reel2_format(tag) not in ("dreier", "glueck", "ritual"):   # Elemente/Stopp/Karte: Zeichen stehen fest bzw. keine
        return ""
    try:
        vorher = set().union(*[zeichen_im_text(h) for h in db.letzte_dreier_hooks(sprache, tag)] or [set()])
    except Exception:  # noqa: BLE001
        return ""
    if not vorher:
        return ""
    from sprachen import zeichen as _name, _SIGN_KEYS
    return ("Im Drei-Zeichen-Reel der letzten zwei Tage waren schon: "
            + ", ".join(_name(_SIGN_KEYS[i], sprache) for i in sorted(vorher))
            + " – heute höchstens EINES davon im Drei-Zeichen-Check (wer sein Zeichen gestern schon gesehen hat, wischt weiter).")


def zeichen_text(sprache: str, info: dict | None = None) -> str:
    oft, frei = zeichen_rotation(sprache)
    heute = [z for z in (info or {}).get("zeichen_heute") or [] if z.get("punkte", 0) > 0]
    if heute:
        # echte Astrologie (Engine): welche Zeichen heute angesprochen sind -- davon die, die laenger nicht dran waren, zuerst
        kandidaten = heute[:7]
        kandidaten = [z for z in kandidaten if z["idx"] not in oft[:6]] + [z for z in kandidaten if z["idx"] in oft[:6]]
        erstes = next((z for z in heute if z["idx"] not in oft), None)
        zeilen = "\n".join(f"- {z['name']}: " + "; ".join(z["gruende"]) + (" (war zuletzt schon dran)" if z["idx"] in oft[:6] else "")
                           for z in kandidaten)
        return ("Welche Sternzeichen heute astrologisch wirklich angesprochen sind (aus der Engine berechnet, stärkste zuerst):\n"
                + zeilen + (f"\nZWEITES REEL mit EINEM Zeichen (Rätsel, Titkos képesség): {erstes['name']} – das stärkste "
                            "Zeichen heute, das zuletzt nicht dran war (außer die THEMEN-IDEE nennt ein bestimmtes Zeichen)."
                            if erstes else "")
                + "\nFür den Drei-Zeichen-Check und das Mitmachen nimm drei Zeichen aus DIESER Liste – bevorzugt "
                "solche, die zuletzt nicht dran waren – und gib jedem Zeichen seinen echten Grund (z. B. „Stier: der Mond steht dir "
                "heute gegenüber …“, in eigenen Worten, ohne Fachjargon). Nichts dazuerfinden, was nicht in den Himmelsdaten steht.")
    if not oft:
        return ""
    from sprachen import zeichen as _name, _SIGN_KEYS
    namen = lambda xs: ", ".join(_name(_SIGN_KEYS[i], sprache) for i in xs)      # noqa: E731
    text = (f"Sternzeichen, die in den letzten Tagen schon im Mittelpunkt standen: {namen(oft)} – stell sie heute NICHT "
            "wieder in den Mittelpunkt (auch nicht im Drei-Zeichen-Check), selbst wenn sie gut ankamen.")
    if frei:
        text += (f" Länger nicht dran waren: {namen(frei)} – nimm für den Drei-Zeichen-Check und das Mitmachen bevorzugt "
                 "Zeichen von dieser Liste (passend zum heutigen Himmel, z. B. über das Element oder die Mondphase). "
                 "Über die Woche soll jedes der zwölf Zeichen drankommen.")
    return text


ART_NAMEN = {"story": "Story", "post": "Feed-Post", "reel": "erstes Reel", "reel2": "zweites Reel"}


def tageszeit(uhr: str) -> str:
    try:
        h = int(str(uhr).split(":")[0])
    except ValueError:
        return ""
    return ("früh am Morgen" if h < 9 else "am Vormittag" if h < 12 else "mittags" if h < 14
            else "am Nachmittag" if h < 18 else "am Abend" if h < 22 else "spät am Abend")


def zeiten_text() -> str:
    """Wann welcher Eintrag erscheint (Uhrzeiten aus den Posten-Einstellungen) -- damit kein Morgen-Post "heute Abend" sagt."""
    try:
        import posten
        z = posten.einstellungen().get("zeiten") or {}
    except Exception:  # noqa: BLE001
        return ""
    teile = [f"{ART_NAMEN[k]} {z[k]} Uhr ({tageszeit(z[k])})" for k in ("story", "reel", "post", "reel2") if z.get(k)]
    if not teile:
        return ""
    return ("Wann die Einträge erscheinen (Ortszeit Wien): " + ", ".join(teile) + ". Schreib passend zur Tageszeit: "
            "ein Morgen-Post sagt nicht „heute Abend“, ein Abend-Post nicht „heute Morgen“. Abends lieber auf den Tag "
            "zurückblicken oder neugierig auf morgen machen, statt anzukündigen, was „heute auf euch wartet“.")


# Woerter fuer Abend/Nacht bzw. Morgen in den vier Sprachen (Pruefung: passt der Text zur Uhrzeit des Postens?)
_ABEND = re.compile(r"\b(heute abend|heute nacht|tonight|this evening|ma este|ma éjjel|ma éjszaka|estére|stasera|stanotte)\b",
                    re.IGNORECASE)
_MORGEN = re.compile(r"\b(heute morgen|heute früh|this morning|ma reggel|reggel óta|stamattina|questa mattina)\b", re.IGNORECASE)
TAGESZEIT = "Tageszeit passt nicht"


def platz_von(post: dict) -> str:
    return "reel2" if post.get("art") == "reel" and post.get("_reel_nr") == 2 else (post.get("art") or "post")


def tageszeit_befunde(post: dict, zeiten: dict) -> list[str]:
    """Ein Post, der frueh morgens erscheint, spricht nicht vom Abend (und umgekehrt)."""
    uhr = zeiten.get(platz_von(post))
    try:
        h = int(str(uhr).split(":")[0])
    except (TypeError, ValueError):
        return []
    sk = post.get("skript") or {}
    alles = " ".join([post.get("titel") or "", post.get("text") or "", sk.get("hook") or ""] + list(sk.get("einblendungen") or []))
    if h < 14 and _ABEND.search(alles):
        return [f"{TAGESZEIT}: erscheint um {uhr} Uhr, spricht aber vom Abend („{_ABEND.search(alles).group(0)}“) – "
                "schreib für den Morgen bzw. den ganzen Tag"]
    if h >= 17 and _MORGEN.search(alles):
        return [f"{TAGESZEIT}: erscheint um {uhr} Uhr, spricht aber vom Morgen („{_MORGEN.search(alles).group(0)}“)"]
    return []


STIL = "Stil"
_PROZENT = re.compile(r"\d+(?:[.,]\d+)?\s?(?:%|százalék\w*|prozent|percent|per ?cento)", re.IGNORECASE)
_FALSCHES_WORT = {"hu": re.compile(r"\bmelyik jel\b|\bcsillagjel\b|\bjeled\b", re.IGNORECASE)}   # richtig: jegy
# Soraya erteilt keine Erlaubnis wie ein Amt ("3 dolgot engedélyezek most neked") -- sie laedt ein
_AMTSTON = {"hu": re.compile(r"\bengedélyez\w*", re.IGNORECASE),
            "de": re.compile(r"\b(genehmige|erlaube) ich dir\b|\bich (genehmige|erlaube) dir\b", re.IGNORECASE),
            "en": re.compile(r"\bI (hereby )?(permit|grant|authori[sz]e|allow) you\b", re.IGNORECASE),
            "it": re.compile(r"\bti (autorizzo|concedo|permetto)\b", re.IGNORECASE)}
_WOERTLICH = {"hu": re.compile(r"\bszó szerint\b", re.IGNORECASE), "de": re.compile(r"\bbuchstäblich\b", re.IGNORECASE),
              "en": re.compile(r"\bliterally\b", re.IGNORECASE), "it": re.compile(r"\bletteralmente\b", re.IGNORECASE)}


# Fachwoerter, die ohne Vorwissen niemand versteht -- im Reel (Hook + Einblendungen) nicht erlaubt
_FACHWORT = {
    "de": re.compile(r"\b(quadrat\w*|trigon\w*|sextil\w*|opposition|konjunktion|aspekt\w*|transit\w*)\b", re.IGNORECASE),
    "en": re.compile(r"\b(square[sd]?|trines?|sextiles?|opposition|conjunctions?|aspects?|transits?)\b", re.IGNORECASE),
    "hu": re.compile(r"\b(kvadrát\w*|négyszög\w*|trigon\w*|szextil\w*|oppozíció\w*|együttáll\w*|fényszög\w*|tranzit\w*)", re.IGNORECASE),
    "it": re.compile(r"\b(quadratur\w*|trigon\w*|sestil\w*|opposizion\w*|congiunzion\w*|aspett\w*|transit\w*)\b", re.IGNORECASE),
}


def stil_befunde(post: dict, sprache: str) -> list[str]:
    """Fest gepruefte Stilfehler, die Claude trotz Regel immer wieder macht -> ein Korrekturdurchgang."""
    sk = post.get("skript") or {}
    alles = " ".join([post.get("text") or "", sk.get("hook") or ""] + list(sk.get("einblendungen") or []))
    out = []
    m = _PROZENT.search(alles)
    if m:
        out.append(f"{STIL}: Prozentzahl im Text („{m.group(0)}“) – sag es als Bild")
    f = _FALSCHES_WORT.get(sprache)
    if f and f.search(alles):
        out.append(f"{STIL}: „{f.search(alles).group(0)}“ – das Sternzeichen heißt auf Ungarisch „jegy“ / „csillagjegy“")
    w = _WOERTLICH.get(sprache)
    if w and w.search(alles):
        out.append(f"{STIL}: „{w.search(alles).group(0)}“ (englisch „literally“) – weglassen")
    fach = _FACHWORT.get(sprache)
    reel = " ".join([sk.get("hook") or ""] + list(sk.get("einblendungen") or [])) if post.get("art") == "reel" else ""
    m = fach.search(reel) if fach and reel else None
    if m:
        out.append(f"{STIL}: Fachwort „{m.group(0)}“ im Reel – ohne Vorwissen unverständlich; die Begründung bleibt, "
                   "aber als Bild in Alltagsworten („stehen nah beieinander“, „ziehen in verschiedene Richtungen“) "
                   "mit der Bedeutung des Planeten, dazu ein konkreter Tipp")
    amt = _AMTSTON.get(sprache)
    bild = " ".join([post.get("titel") or "", post.get("untertitel") or ""]
                    + [str(f.get("titel") or "") + " " + str(f.get("text") or "") for f in (post.get("_folien") or [])])
    m = amt.search(alles + " " + bild) if amt else None
    if m:
        out.append(f"{STIL}: „{m.group(0)}“ klingt wie eine Behörde – Soraya erlaubt nichts, sie lädt ein "
                   "(z. B. „3 dolog, amit most megengedhetsz magadnak“)")
    return out


# Das zweite Reel wechselt je Wochentag das Format (Wunsch Attila 18.11.: "wird langweilig", "spielerisch, zum
# Antworten bringen"). Alle Formate laden zu einer leichten, spielerischen Antwort ein.
# 09.12. (Wunsch Attila): Drei-Zeichen-Formate liefen schwach („Ma három jegy…“ ~10 Reaktionen), die Karten auch ->
# Di Rätsel, Mi Mythos & Wissen, Do Titkos képesség, Sa Beziehungen; Mo Woche, Fr Stopp, So App-Reel bleiben.
# Feste Anlaesse aus inhalte/themen.json (Mikulás, „A fény visszatér“, Napforduló …) ersetzen an ihrem Tag das Format.
REEL2_FORMATE = {0: "woche", 1: "raetsel", 2: "wissen", 3: "titok", 4: "stopp", 5: "kapcsolat", 6: "dreier"}
THEMEN_FORMATE = {"raetsel", "wissen", "titok", "kapcsolat", "anlass"}       # bekommen eine Idee aus dem Themen-Pool DREI_IM_HOOK = {"dreier", "glueck", "ritual", "element"}        # Hook "Name, Name, Name: Aussage"
REEL2_NAMEN = {"woche": "Deine Woche in einem Wort", "dreier": "Drei-Zeichen-Check", "glueck": "3 Glückspilze", "ritual": "Ritual für 3 Zeichen",
               "element": "Elemente-Check", "stopp": "Stopp bei deinem Zeichen", "karte": "Wähl eine Karte",
               "raetsel": "Rätsel „Egyet kivéve“", "wissen": "Mythos & Wissen", "titok": "Titkos képesség",
               "kapcsolat": "Beziehungen", "anlass": "Besonderer Tag"}
REEL2_TEXTE = {
    "raetsel": ("Rätsel „Egyet kivéve“ (das Muster der erfolgreichsten Posts): EIN Sternzeichen – aus der Liste der heute "
                "angesprochenen Zeichen, möglichst eines, das zuletzt nicht dran war, oder das Zeichen der THEMEN-IDEE. Hook: "
                "eine treffende Beobachtung über das typische Verhalten des Zeichens + ein Bruch (z. B. „Rák, te mindenkinek "
                "megérzed a szívét. Egyet kivéve.“, höchstens 14 Wörter). Genau 3 Einblendungen (je höchstens 60 Zeichen): "
                "1. der Grund aus dem Himmel in Alltagsworten, 2. ein konkretes Alltagsbild, 3. die Auflösung („a sajátodat“) "
                "mit einem hoffnungsvollen Satz. \"titel\": der Name des Zeichens. Bildunterschrift: Hook, 1–2 kurze Absätze, "
                "die die Auflösung NICHT verraten („Hogy kit, a videó végén kiderül. 👇“), dann eine echte Frage."),
    "wissen": ("„Mythos & Wissen“ – ein echtes, sicher stimmendes Stück Astrologie-Geschichte oder Himmelskunde (Ideen: "
               "THEMEN-IDEE). Hook = die Frage (höchstens 10 Wörter, z. B. „Bak, tudtad, miért pont 12 csillagjegy van?“). Genau 3 "
               "Einblendungen (je höchstens 60 Zeichen), die es Schritt für Schritt erklären – der Hook beginnt mit einem Sternzeichen („Rák, tudtad, hogy egyetlen alma hazavezethet?“); die letzte bringt den "
               "überraschenden Kern. Nur Fakten, die sicher stimmen – im Zweifel weglassen. \"titel\": die Frage kurz. "
               "Bildunterschrift: Hook, 2–3 kurze Absätze mit etwas mehr Hintergrund, dann eine echte Frage."),
    "titok": ("„Titkos képesség“: EIN Sternzeichen (wie beim Rätsel ausgewählt) und eine überraschende, positive Stärke, über "
              "die es selten spricht. Hook z. B. „Skorpió, van egy képességed, amiről nem beszélsz.“ (höchstens 12 Wörter). "
              "Genau 3 Einblendungen: 1. wann man sie bemerkt (Alltagsbild), 2. warum sie heute zählt (Grund aus dem Himmel "
              "in Alltagsworten), 3. die Fähigkeit selbst als Auflösung. \"titel\": der Name des Zeichens. Bildunterschrift "
              "verrät die Fähigkeit nicht und endet mit einer echten Frage."),
    "kapcsolat": ("„Beziehungen“ mit Augenzwinkern (Ideen: THEMEN-IDEE, z. B. „Mit árul el rólad, hogyan veszekszel?“ – dann "
                  "genau 3 Einblendungen, die die Geschichte allein erzählen; der Hook nennt ein Sternzeichen). "
                  "Liebevoll und spielerisch, nie verletzend, nichts Privates. Eine Aussage über die Venus nur, wenn die "
                  "HIMMELSDATEN einen echten Venus-Winkel nennen. \"titel\": kurz. Bildunterschrift: Hook, 2 kurze Absätze, "
                  "dann eine Frage, die man mit dem eigenen Zeichen oder Element beantwortet."),
    "anlass": ("Heute ist ein besonderer Tag – das zweite Reel gehört ganz diesem Anlass (siehe THEMEN-IDEE): Hook nach der "
               "Idee (höchstens 12 Wörter, beginnt mit einem Sternzeichen), genau 3 Einblendungen (je höchstens 60 Zeichen), "
               "warm und hoffnungsvoll, Daten und Uhrzeiten nur aus den HIMMELSDATEN. Bildunterschrift: Hook, 2 kurze "
               "Absätze, eine echte Frage."),
    "woche": ("„Deine Woche in einem Wort“ (Montag, Wochenstart): der Hook ist GENAU „Deine Woche in einem Wort“ in der "
              "Zielsprache (en „Your week in one word“, hu „A heted egy szóban“, it „La tua settimana in una parola“), ohne "
              "weitere Wörter. Dann GENAU 12 Einblendungen in der Reihenfolge Widder, Stier, Zwillinge, Krebs, Löwe, Jungfrau, "
              "Waage, Skorpion, Schütze, Steinbock, Wassermann, Fische – jede „Name: Wort“ mit EINEM Wort (höchstens zwei) nach "
              "dem Doppelpunkt, positiv und konkret für diese Woche (z. B. „Kos: Bátorság“, „Bika: Nyugalom“), alle verschieden, "
              "passend zum Himmel der Woche. Das Video dreht ein Sternzeichen-Rad, jedes Zeichen knapp zwei Sekunden. \"titel\": der "
              "Hook. Bildunterschrift: Hook, dann die 12 Zeilen als kurze Liste, je Zeile „Name: Wort – ein kurzer Satz, warum“ "
              "(in Alltagsworten), dann eine echte, offene Frage (z. B. „Melyik szó illik a legjobban a hetedhez?“) – kein Emoji-Abstimmen. Nach den 12 Zeichen kommt EINE 13. Abschlusszeile ohne Sternzeichen (z. B. „Melyik üzenet talált a szívedbe? ✨“), damit die Fische nicht abgeschnitten werden."),
    "glueck": ("„Die 3 Glückspilze von heute“ – ein kleines Spiel mit Rangliste: die drei Sternzeichen, die heute am "
               "meisten Rückenwind haben (aus den Himmelsdaten begründet). Hook GENAU: die drei Namen mit Komma, Doppelpunkt, "
               "dann die Aussage (höchstens 8 Wörter, z. B. „Waage, Stier, Fische: ihr habt heute Glück“). Reihenfolge im Hook "
               "und in den Einblendungen = Platz 3, Platz 2, Platz 1 (das Video zeigt dazu „3“, „2“, „1“ – die Spannung steigt). "
               "Genau 3 Einblendungen, jede „Name: ein konkreter Glücksmoment heute“ (höchstens 8 Wörter), die letzte "
               "(Platz 1) ist die schönste. \"titel\": „3 Glückspilze“ in der Zielsprache. Bildunterschrift: Hook, je Zeichen "
               "ein kurzer Absatz „Platz 3 – Name: …“, „Platz 2 – …“, „Platz 1 – …“, dann die Kommentar-Frage, spielerisch: "
               "eine echte, offene Frage (z. B. „Neked mi volt ma a legszebb pillanatod?“) – kein Emoji-Kommando."),
    "ritual": ("„Kleines Ritual für 3 Zeichen“: drei Sternzeichen (passend zum Himmel), für jedes ein Mini-Ritual für heute, "
               "das in einer Minute geht (eine Kerze, drei Atemzüge, ein Satz ans Fenster, ein Glas Wasser mit einem Wunsch …) – "
               "warm, ruhig, nicht übertrieben esoterisch. Hook GENAU: die drei Namen mit Komma, Doppelpunkt, dann z. B. „euer "
               "Ritual für heute“ (höchstens 8 Wörter, passend zur Uhrzeit des Reels). Genau 3 Einblendungen „Name: das Ritual“ "
               "(höchstens 8 Wörter). \"titel\": die drei Namen. Bildunterschrift: Hook, je Zeichen ein kurzer Absatz mit dem "
               "Ritual und warum es heute passt, dann eine echte, offene Frage (z. B. „Nálatok "
               "melyik téli szokás a legkedvesebb?“) – kein Emoji-Kommando."),
    "element": ("„Elemente-Check“: heute steht EIN Element im Mittelpunkt – Feuer, Erde, Luft oder Wasser –, passend zum "
                "Himmel (z. B. Element des Mondzeichens) und möglichst eines, dessen Zeichen zuletzt nicht dran waren. Die drei "
                "Zeichen sind genau die drei dieses Elements (Feuer: Widder, Löwe, Schütze · Erde: Stier, Jungfrau, Steinbock · "
                "Luft: Zwillinge, Waage, Wassermann · Wasser: Krebs, Skorpion, Fische). Hook GENAU: die drei Namen mit Komma, "
                "Doppelpunkt, dann die Aussage über das Element heute (höchstens 8 Wörter). Genau 3 Einblendungen „Name: …“, je "
                "Zeichen anders. \"titel\": der Name des Elements (z. B. „Feuer“). Bildunterschrift: Hook, je Zeichen ein "
                "kurzer Absatz, dann eine echte, offene Frage – kein Abstimmen per Emoji."),
    "stopp": ("„Stopp bei deinem Zeichen“ – ein Spiel zum Anhalten: der Hook ist GENAU der Satz „Stopp bei deinem Zeichen“ in der "
              "Zielsprache (en „Stop at your sign“, hu „Állj meg a csillagjegyednél“, it „Fermati al tuo segno“), ohne weitere "
              "Wörter. Dann GENAU 12 Einblendungen in der Reihenfolge Widder, Stier, Zwillinge, Krebs, Löwe, Jungfrau, Waage, "
              "Skorpion, Schütze, Steinbock, Wassermann, Fische – jede „Name: Botschaft“ mit höchstens 5 Wörtern nach dem "
              "Doppelpunkt (das Video zeigt jede nur knapp zwei Sekunden): eine kleine, positive, konkrete Botschaft für heute, "
              "alle verschieden. \"titel\": der Hook. Bildunterschrift: Hook, dann die 12 Zeilen als kurze Liste (je Zeile "
              "„Name: Botschaft“), dann eine echte, offene Frage (z. B. „Neked melyik mondat jött ma a legjobbkor?“) – kein ✅/❌-Abstimmen. Nach den 12 Zeichen kommt EINE 13. Abschlusszeile ohne Sternzeichen (z. B. „Melyik üzenet talált a szívedbe? ✨“). Keine zwei Zeichen mit demselben Verb oder Satzanfang."),
    "karte": ("„Wähl eine Karte“ – ein kleines Spiel: der Hook ist GENAU „Wähl eine Karte: 1, 2 oder 3“ in der Zielsprache (en "
              "„Pick a card: 1, 2 or 3“, hu „Válassz egy kártyát: 1, 2 vagy 3“, it „Scegli una carta: 1, 2 o 3“). Das Video "
              "zeigt erst drei verdeckte Karten (Zeit zum Wählen) und deckt sie dann nacheinander auf. Genau 3 Einblendungen "
              "„Karte 1: Botschaft“, „Karte 2: …“, „Karte 3: …“ (das Wort „Karte“ in der Zielsprache, höchstens 8 Wörter nach "
              "dem Doppelpunkt): drei verschiedene, warme Botschaften für heute zum Lebensthema – keine Sternzeichen nötig, "
              "jede passt für jeden. \"titel\": „Wähl eine Karte“ in der Zielsprache. Bildunterschrift: Hook, ein Satz „Nimm "
              "dir einen Moment und wähl eine Zahl …“, dann je Karte ein kurzer Absatz, dann eine echte, offene Frage "
              "(z. B. „Melyik üzenetre volt ma a legnagyobb szükséged?“)."),
}


# Spiel-Formate mit festem Hook: der Satz wird nach dem Schreiben und dem Lektorat hart gesetzt
# (27.11.: aus „Állj meg a csillagjegyednél“ wurde „Keresd meg a jegyed – ez szól neked ma estére“)
FESTE_HOOKS = {
    "woche": {"de": "Deine Woche in einem Wort", "en": "Your week in one word", "hu": "A heted egy szóban",
              "it": "La tua settimana in una parola"},
    "stopp": {"de": "Stopp bei deinem Zeichen", "en": "Stop at your sign", "hu": "Állj meg a csillagjegyednél",
              "it": "Fermati al tuo segno"},
    "karte": {"de": "Wähl eine Karte: 1, 2 oder 3", "en": "Pick a card: 1, 2 or 3", "hu": "Válassz egy kártyát: 1, 2 vagy 3",
              "it": "Scegli una carta: 1, 2 o 3"},
}


def fester_hook(post: dict, sprache: str, tag: date) -> None:
    """Zweites Reel eines Spiel-Formats: Hook (und erste Textzeile, beim Rad/Raster auch der Titel) genau wie vorgegeben."""
    fmt = reel2_format(tag)
    if post.get("art") != "reel" or post.get("_reel_nr") != 2 or fmt not in FESTE_HOOKS or app_funktion(tag):
        return
    soll = FESTE_HOOKS[fmt].get(norm(sprache))
    sk = post.get("skript")
    if not soll or not isinstance(sk, dict):
        return
    alt = (sk.get("hook") or "").strip()
    post["skript"] = {**sk, "hook": soll}
    if fmt in ("woche", "stopp"):
        post["titel"] = soll
    text = post.get("text") or ""
    erste, _, rest = text.partition("\n")
    if alt and erste.strip() == alt:
        post["text"] = soll + ("\n" + rest if rest else "")


_HOOK_MAX = 110


def hook_wie_text(post: dict) -> None:
    """Die erste Zeile im Video = die spannende erste Zeile des Post-Texts (21.12.: Text „Bika, tudtad, hogy … egy tyúk
    ül a csibéivel?“, im Video nur „A Bika csillagkép hátán egy apró csillagcsokor ragyog:“ – bei 0:02 brachen die meisten
    ab). Nur beim ersten Reel und bei Reels ohne festen Hook, wenn die erste Zeile ein Sternzeichen nennt, neugierig endet
    (? oder …) und kurz genug ist."""
    sk = post.get("skript")
    if post.get("art") != "reel" or not isinstance(sk, dict):
        return
    if (post.get("_reel_nr") == 2 or (post.get("meta") or {}).get("reel_nr") == 2) and reel2_fest(post):
        return
    zeile = (post.get("text") or "").strip().split("\n")[0].strip()
    m = re.match(r"(.{10,%d}?(?:\?|…|\.\.\.))(?=\s|$)" % _HOOK_MAX, zeile)   # erster Satz, der neugierig endet
    erste = m.group(1).strip() if m else ""
    if not erste or erste == (sk.get("hook") or "").strip():
        return
    import medien
    if medien.zeichen_aus_text(erste) is None:
        return
    post["skript"] = {**sk, "hook": erste}


def reel2_fest(post: dict) -> bool:
    """Hat das Reel einen festen Format-Hook („A heted egy szóban“, „Állj meg a csillagjegyednél“ …)?"""
    hook = ((post.get("skript") or {}).get("hook") or "").strip()
    return any(hook == v for d in FESTE_HOOKS.values() for v in d.values())


def reel2_format(tag: date) -> str:
    if themen.anlass(tag):                  # Mikulás, „A fény visszatér“, Napforduló, Szenteste, Silvester
        return "anlass"
    return REEL2_FORMATE[tag.weekday()]


def reel2_text(tag: date) -> str:
    f = reel2_format(tag)
    if f not in REEL2_TEXTE or app_funktion(tag):
        return ""
    return "FORMAT DES ZWEITEN REELS HEUTE: " + REEL2_TEXTE[f]


ZEICHEN_FEHLT = "Sternzeichen fehlt"


def zeichen_befunde(post: dict, fmt: str = "dreier") -> list[str]:
    """Reels mit Sternzeichen-Namen laufen viel besser (Facebook-Zahlen 08.11.: 8.600 statt 250 Aufrufe):
    erstes Reel nennt im Hook mindestens ein Zeichen; das zweite folgt dem Format des Tages (REEL2_FORMATE)."""
    if post.get("art") != "reel":
        return []
    sk = post.get("skript") or {}
    hook = sk.get("hook") or ""
    ein = [e for e in sk.get("einblendungen") or [] if (e or "").strip()]
    n = len(zeichen_im_text(hook))
    if post.get("_reel_nr") == 2:
        if fmt in ("stopp", "woche"):
            ein = [e for e in ein if zeichen_im_text(e.split(":")[0])]     # v2: + eine Abschlusszeile erlaubt
            if len(ein) != 12:
                return [f"{ZEICHEN_FEHLT}: „{REEL2_NAMEN[fmt]}“ braucht genau 12 Einblendungen „Name: …“, "
                        "Widder bis Fische"]
            if fmt == "woche" and any(len((e.split(":", 1) + [""])[1].split()) > 2 for e in ein):
                return [f"{ZEICHEN_FEHLT}: „{REEL2_NAMEN[fmt]}“ – nach dem Doppelpunkt nur EIN Wort (höchstens zwei)"]
            return []
        if fmt in ("raetsel", "titok"):
            return [] if n >= 1 else [f"{ZEICHEN_FEHLT}: „{REEL2_NAMEN[fmt]}“ – der Hook nennt das Sternzeichen beim Namen"]
        if fmt in ("wissen", "kapcsolat", "anlass"):
            return []
        if fmt == "karte":
            if len(ein) != 3 or any(":" not in e for e in ein):
                return [f"{ZEICHEN_FEHLT}: „Wähl eine Karte“ braucht genau 3 Einblendungen „Karte 1: …“, „Karte 2: …“, „Karte 3: …“"]
            return []
        if n < 3:
            return [f"{ZEICHEN_FEHLT}: das zweite Reel ({REEL2_NAMEN.get(fmt, fmt)}) – der Hook beginnt mit drei Sternzeichen "
                    "(„Name, Name, Name: Aussage“)"]
        if fmt == "element" and len({i % 4 for i in zeichen_im_text(hook)}) != 1:
            return [f"{ZEICHEN_FEHLT}: beim Elemente-Check sind es die drei Zeichen EINES Elements "
                    "(z. B. Widder, Löwe, Schütze)"]
        return []
    if n < 1:
        return [f"{ZEICHEN_FEHLT}: der Hook des ersten Reels nennt kein Sternzeichen beim Namen"]
    return []


ZEICHEN_WIEDERHOLT = "Zeichen wiederholt"


def wiederholung_befunde(post: dict, sprache: str, tag: date) -> list[str]:
    """Das zweite Reel (Drei-Zeichen-Check) darf hoechstens EIN Zeichen aus den Drei-Zeichen-Reels der letzten zwei Tage
    wiederholen -- Facebook-Zahlen 17.11.: Bika + Halak zwei Abende hintereinander -> 529 statt ~11.000 Aufrufe."""
    if post.get("art") != "reel" or post.get("_reel_nr") != 2 or reel2_format(tag) == "element":
        return []
    jetzt = zeichen_im_text((post.get("skript") or {}).get("hook") or "")
    if len(jetzt) < 2:
        return []
    try:
        vorher = [zeichen_im_text(h) for h in db.letzte_dreier_hooks(sprache, tag)]
    except Exception:  # noqa: BLE001
        return []
    from sprachen import zeichen as _name, _SIGN_KEYS
    for v in vorher:
        gleich = jetzt & v
        if len(gleich) >= 2:
            namen = ", ".join(_name(_SIGN_KEYS[i], sprache) for i in sorted(gleich))
            alle = ", ".join(_name(_SIGN_KEYS[i], sprache) for i in sorted(set().union(*vorher)))
            return [f"{ZEICHEN_WIEDERHOLT}: {namen} waren schon im Drei-Zeichen-Reel der letzten Tage ({alle}) – nimm "
                    "höchstens EIN Zeichen davon, die anderen aus den Zeichen, die länger nicht dran waren"]
    return []


def _posten_zeiten() -> dict:
    try:
        import posten
        return posten.einstellungen().get("zeiten") or {}
    except Exception:  # noqa: BLE001
        return {}


def nur_facebook(plattformen: list[str] | None) -> bool:
    return bool(plattformen) and set(plattformen) == {"facebook"}


# Einmal pro Woche (Sonntag) zeigt das zweite Reel eine Funktion der App -- weiter als Drei-Zeichen-Check,
# denn das Format bringt die meisten Aufrufe. Die Funktion wechselt jede Woche.
APP_REEL_TAG = 6                       # Sonntag
APP_FUNKTIONEN = [
    ("mondzeichen", "dein Mondzeichen in 10 Sekunden (Schnellstart: nur Geburtsdatum, ohne Konto) – zeigt, wie man "
                    "fühlt, was man braucht, warum man anders tickt als das Sonnenzeichen sagt"),
    ("partner", "der Partner-Vergleich in Prozent – wie gut zwei Menschen wirklich zusammenpassen (Liebe, Alltag, Streit)"),
    ("horoskop", "das persönliche Tageshoroskop – jeden Tag aus dem eigenen Geburtshoroskop berechnet, nicht nur fürs Sternzeichen (auch Woche und Monat)"),
    ("radix", "das Geburtshoroskop mit Deutung – Aszendent, Mond und alle Planeten, Kapitel für Kapitel erklärt"),
]


# Reels kosten im Tagesplan am meisten Text -- in diesen Sprachen nur einmal pro Woche (Freitag), sonst Feed-Post + Story.
# Railway: REELS_WOECHENTLICH=de,en (Standard), leer = jeden Tag Reels in allen Sprachen
REEL_WOCHENTAG = 4                     # Freitag


def reels_woechentlich() -> set[str]:
    roh = os.environ.get("REELS_WOECHENTLICH")
    roh = "de,en" if roh is None else roh
    return {norm(x) for x in roh.split(",") if x.strip()}


def reels_heute(sprache: str, tag: date) -> bool:
    return norm(sprache) not in reels_woechentlich() or tag.weekday() == REEL_WOCHENTAG


OHNE_REELS_TEXT = ("HEUTE OHNE REELS in dieser Sprache: liefere nur ZWEI Einträge – den Feed-Post (1.) und die Story (3.). "
                   "Die beiden Reels (2. und 4.) entfallen heute; alle anderen Regeln gelten unverändert.")


def app_funktion(tag: date) -> tuple[str, str] | None:
    """Am App-Reel-Tag die Funktion dieser Woche, sonst None."""
    if tag.weekday() != APP_REEL_TAG:
        return None
    return APP_FUNKTIONEN[tag.isocalendar()[1] % len(APP_FUNKTIONEN)]


def app_reel_text(tag: date) -> str:
    f = app_funktion(tag)
    if not f:
        return ""
    return ("HEUTE ist das zweite Reel das wöchentliche App-Reel – ein ganz normaler, warmer Drei-Zeichen-Check (Hook "
            "„Name, Name, Name: Aussage“ zum Lebensthema des Tages), der erst AM ENDE leise auf die App zeigt. Die drei "
            "Einblendungen und die drei Absätze der Bildunterschrift sind echte, positive Himmelsbotschaften für jedes Zeichen "
            "– sie nennen die App NICHT und behaupten nichts darüber, was die App zeigt. Die App kommt nur an zwei Stellen "
            f"vor: im \"schluss\" und in EINEM ruhigen Satz vor der Kommentar-Frage, der neugierig macht auf: {f[1]} "
            "(z. B. „Wie dein eigener Tag aussieht, verrät dir dein persönliches Horoskop in der Soraya-App – gratis.“). "
            "Nichts versprechen, was sie nicht kann (sie liest keine Vergangenheit und sagt nichts über den Beruf voraus). "
            "\"untertitel\" und \"titel\" ohne App-Namen. Kein Werbeton: keine Wörter wie „nur ein paar Klicks“, "
            "„jetzt“, „sofort“, „Download“ – wie eine Freundin, die nebenbei einen Tipp gibt.")


def publikum_text(plattformen: list[str]) -> str:
    zeilen = [PUBLIKUM[p] for p in plattformen if p in PUBLIKUM]
    if not zeilen:
        return ""
    return ("Wo diese Texte erscheinen und wer dort liest – schreib genau für diese Menschen (Ton, Themen, Beispiele):\n"
            + "\n".join(f"- {z}" for z in zeilen))


def _frage(info: dict, sprache: str, bisherige: list[str], zielgruppe: dict | None, thema: dict,
           vorbilder: list[str], erkenntnis: str = "", anfaenge: list[str] | None = None,
           phasen: tuple | None = None, form: tuple | None = None, zuletzt_motive: list[str] | None = None,
           publikum: str = "", zeiten: str = "", zeichen_hinweis: str = "", themen: tuple | None = None,
           botschaften: str = "") -> str:
    profil = zielgruppen_text(zielgruppe)
    themen = themen or lebensthemen(himmel.heute(), sprache)
    return (
        "Himmelsdaten für den Tag des Posts (bereits in der Zielsprache benannt):\n"
        f"{himmel.als_text(info)}\n\n"
        f"{redaktion.thema_text(thema, APP_HINWEIS[sprache], cta_heute(date.fromisoformat(info['datum']) if info.get('datum') else himmel.heute()))}\n\n"
        + (f"{publikum}\n\n" if publikum else "")
        + (f"{zeiten}\n\n" if zeiten else "")
        + (f"{zeichen_hinweis}\n\n" if zeichen_hinweis else "")
        + (f"{profil}\n\n" if profil else "")
        + ("Diese eigenen Posts kamen zuletzt am besten an (Besuche, neue Konten, Reaktionen):\n"
           + "\n".join(f"- {v}" for v in vorbilder) + "\n\n" if vorbilder else "")
        + (f"{erkenntnis}\n\n" if erkenntnis else "")
        + "Überschriften der letzten Tage (nicht wiederholen):\n"
        + ("\n".join(f"- {t}" for t in bisherige) if bisherige else "- (noch keine)")
        + ("\n\nAnfänge (erste Zeilen) der letzten Tage – nicht ähnlich beginnen:\n"
           + "\n".join(f"- {a}" for a in anfaenge) if anfaenge else "")
        + (f"\n\n{botschaften}" if botschaften else "")
        + "\n\nLebensbereich heute (daraus kommt der konkrete Alltags-Moment):\n"
        + f"1. (Feed-Post, erstes Reel) {themen[0]}\n2. (Story, zweites Reel) {themen[1]}"
        + "\n\nSymbole für \"motiv\" (jeder der Posts bekommt ein ANDERES Symbol; nimm auch gern die selteneren):\n"
        + "\n".join(f"- {k}: {v}" for k, v in symbole.BEDEUTUNG.items())
        + (f"\nZuletzt benutzt (diesmal möglichst andere): {', '.join(dict.fromkeys(zuletzt_motive))}" if zuletzt_motive else "")
        + f"\n\n{sprach_anweisung(sprache)}"
    )


def _aufbereiten(daten: dict, sprache: str, thema_name: str = "", reels: bool = True) -> list[dict]:
    posts, ohne_reels, reels = [], not reels, 0
    for i, p in enumerate(daten.get("posts", [])[:4]):
        if ohne_reels and p.get("art") == "reel":
            continue
        skript = p.get("skript") or {}
        punkte = [x.strip() for x in (p.get("bild_punkte") or []) if x and x.strip()][:3]
        folien = [{"titel": str(f.get("titel") or "").strip()[:80], "text": str(f.get("text") or "").strip()[:260]}
                  for f in (p.get("folien") or []) if str(f.get("titel") or f.get("text") or "").strip()][:4]
        posts.append({
            **{k: v for k, v in p.items() if k not in ("bild_punkte", "folien", "motiv")},
            "_motiv": p.get("motiv"),
            "sprache": sprache,
            "skript": skript if p.get("art") == "reel" and (skript.get("hook") or skript.get("szenen")) else None,
            "_bild_punkte": punkte if p.get("art") == "post" else (punkte[:2] if p.get("art") == "story" and len(punkte) >= 2 else []),
            "_folien": folien if p.get("art") == "post" and len(folien) >= 2 else [],
        })
        if p.get("art") == "reel":
            reels += 1
            if reels > 2:                       # hoechstens zwei Reels am Tag
                posts.pop()
                continue
            if reels == 2:
                posts[-1]["_reel_nr"] = 2
        if p.get("art") in ("post", "reel"):
            # genau eine leichte Frage zum Kommentieren -- falls Claude sie vergessen hat
            umfrage = len(punkte) if p.get("art") == "post" and thema_name == "Mitmachen" else 0
            sk_ = p.get("skript") or {}
            eins = len(zeichen_im_text(" ".join([p.get("titel") or "", sk_.get("hook") or "",
                                                 (p.get("text") or "").split("\n", 1)[0]]))) == 1
            posts[-1]["text"] = redaktion.mit_kommentar_frage(
                posts[-1].get("text") or "", sprache, f"{sprache}-{thema_name}-{i}-{p.get('titel') or ''}", umfrage, eins)
    return posts


V2_REGELN_HU = """CONTENT STUDIO v2 – REGELN FÜR UNGARISCH (Facebook „Soraya Luxury Astrology“, Leserinnen und Leser 40–70).
Was die Zahlen zeigen: ~98 % der Aufrufe kommen von Nicht-Followern. Facebook verteilt nur weiter, wenn die ersten
Sekunden halten und echte Kommentare kommen. Hits: „Halak, holnap hajnalban égi vendég érkezik hozzád…“ (31.326 Aufrufe,
179 Kommentare), „Nyilas, van egy régi magyar mondás, amelyet ma neked kellene meghallanod…“, „Rák, egyet kivéve…“,
„Ikrek, azt az egyet mégsem…“, „Vízöntő, az éjszaka valamit üzent neked…“. Flops: Einstiege ohne Sternzeichen
(„Van egy barátnőd…?“ 157 Aufrufe, Absprung nach 2–4 Sekunden).

1. HOOK-FORMEL (jeder Feed-Post und jedes Reel, erste Zeile): „[Sternzeichen], + [Geheimnis / alte Weisheit / was heute
   am Himmel passiert] …“ – höchstens ca. 60 Zeichen, endet oft mit „…“ oder „?“, verrät die Auflösung NICHT (die kommt
   in Zeile 2 oder 3 des Videos). Auch allgemeine Themen (Freundschaft, Geschichte, Sonnenwende, Liebe) hängen an einem
   Zeichen: statt „Van egy terved…?“ → „Kos, Oroszlán, Nyilas – ma nektek kedvez az ég egy új kezdethez…“. Bewährte
   Muster: Rätsel („Egyet kivéve…“, „Azt az egyet mégsem…“, „Hárman vagytok – de csak egyikőtöknek…“), Ankündigung
   („holnap hajnalban valaki hozzád érkezik…“, „az éjszaka valamit üzent neked…“), Weisheit („van egy régi magyar
   mondás, amelyet ma neked kellene meghallanod…“), Wissen („tudtad, hogy egyetlen alma hazavezethet?“). Jedes Zeichen
   ist heute höchstens EINMAL Hauptzeichen.
2. REEL-ZEILEN: genau 3 Einblendungen, die die Geschichte ALLEIN erzählen (die Zuschauer sehen den Post-Text nicht –
   keine Zeile setzt Wissen daraus voraus; schlecht: „Kopernikusz megfejtette.“ – was?). Zeile 1 = Fakt/Bild, Zeile 2 =
   Bedeutung, Zeile 3 = positive persönliche Botschaft (oft mit ✨). Kurze, klare Sätze, keine Fachwörter, nicht jede
   Zeile mit „ma“, kein Wort in zwei Zeilen hintereinander. Beispiel: „Régen karácsonykor egy almát annyi szeletre
   vágtak, ahányan a családban voltak“ → „Aki evett belőle, úgy hitték, bárhol jár, mindig hazatalál“ → „Rák, ma a Hold
   is veled van – a szíved is hazatalál ✨“. 12-Zeichen-Reel: 12 Zeilen (Kos bis Halak) + eine 13. Abschlusszeile.
3. KEIN ENGAGEMENT-KÖDER (Facebook stuft die Seite sonst herab): kein Abstimmen per Emoji/Reaktion („Írd meg: ✅ vagy
   ❌“, „❤️ ha igen“), kein Markieren („jelöld meg…“), kein Teilen-Fordern („oszd meg“, „küldd tovább/el“), keine
   Kommentar-Kommandos („írd, hogy IGEN“, „írd meg kommentben a jegyed“), kein „lájkold“. Erlaubt: EINE echte, offene
   Frage am Ende, auf die man gern persönlich antwortet („Te mit tennél le ma a legszívesebben?“, „Nálatok melyik
   családi szokás a legkedvesebb?“, „Neked ki az, aki mellett mindig önmagad lehetsz?“). Keine Links, nie „Link a bióban“.
4. ASTROLOGIE: nur, was im STERNSTAND ZUR VERÖFFENTLICHUNG steht – zur Uhrzeit DIESES Eintrags (bis 16 Uhr kann der Mond
   schon das Zeichen gewechselt haben). Zeitform passend: „ma reggel találkozott“ (vorbei) vs. „délután …“ (kommt noch).
   „összeér / találkozik“ nur bei Konjunktion; „harmonikus fényszög“ = Trigon/Sextil; „feszültség / derékszög“ = Quadrat –
   und Spannung immer positiv auflösen („próbára tesz – és ez jót tesz neked“). Der Mond ist kein „bolygó“ („a Hold“,
   „égitest“, beim Rák „uralkodód, a Hold“). „a Napod / a Vénuszod“ meint das Geburtshoroskop, nicht den Himmel heute. Was
   jeden Monat passiert (Mond trifft Saturn, Halbmond), ist nie „ritka“. Fachwörter übersetzen: statt „uralkodó“,
   „tűzjegy“, „elem“, „retrográd“ → „az Oroszlán saját csillaga“, „bátor és tüzes, mint te“, „lelassított“.
5. TRADITION: jeder Eintrag verbindet den Himmel mit dem zugeteilten Brauch oder Sprichwort (siehe UNGARISCHE TRADITION).
6. STIL: klug, weise, ein wenig geheimnisvoll, neugierig machend – aber positiv und für jeden verständlich, nie
   bedrückend oder bedrohlich. Bilder aus dem Alltag (Küchenfenster, Suppe, Adventskerze, Schnee auf dem Weg, Kaffee am
   Morgen) statt rätselhafter Metaphern. „barátnő“ meiden (Männer lesen mit) → „barát“.
7. FELDER: "titel" = Bild-Überschrift, "untertitel" = Unterzeile, "hashtags" = genau 4–5 mit #soraya (bei einem Brauch
   zusätzlich #hagyomány), "fb_beschreibung" höchstens 200 Zeichen inkl. 3–5 Hashtags mit #soraya, erster Satz mit
   Sternzeichen, "musik_tipp" ein Suchbegriff. Beispiel fb_beschreibung (128 Zeichen): „Rák, egy régi karácsonyi
   szokás szerint egyetlen alma is hazavezethet. Tudod, hogyan? 🍎 #soraya #rák #hagyomány #karácsony“."""


def cta_heute(tag: date) -> bool:
    """App-Hinweis im Feed-Post nur jeden dritten Tag (Content Studio v2, 18.12.: „höchstens in jedem 3. Post“)."""
    return tag.toordinal() % 3 == 0


def cta_regel(sprache: str, tag: date) -> str:
    if not cta_heute(tag):
        return ". HEUTE OHNE App-Hinweis und ohne Handlungsaufforderung."
    if norm(sprache) == "hu":
        return (", zum Schluss ein App-Hinweis mit Nutzen davor, genau in dieser Form: „[Nutzen, z. B.: Hogy a te jegyed mit "
                f"árul el…], azt a Soraya appban megnézheted. {APP_HINWEIS['hu']}“ – nie „Link a bióban“, und nicht bei "
                "traurigen Themen (Trauer, Krankheit, Einsamkeit); dann ohne Hinweis.")
    return (f", zum Schluss ein App-Hinweis als Hilfe formuliert, wörtlich: „{APP_HINWEIS[sprache]}“ – aber nicht bei "
            "traurigen Themen (Trauer, Krankheit, Einsamkeit); dann ohne Hinweis.")


# Voll-/Neumond: sanfte Emoji-Einladung erlaubt (Wunsch Attila 19.12.: laut Meta-Seitenassistent brachte „Írj egy 🌕-t“
# beim Telihold-Reel vom 24.11. 342 Kommentare). Nur an diesen Tagen, an allen anderen bleibt die echte Schlussfrage.
MOND_EMOJI = {
    "hu": {"full_moon": "Ha érzed a telihold erejét, írj egy 🌕-t", "new_moon": "Ha te is új kezdetre vágysz, írj egy 🌑-t"},
    "de": {"full_moon": "Spürst du die Kraft des Vollmonds? Schreib ein 🌕", "new_moon": "Bereit für einen Neubeginn? Schreib ein 🌑"},
    "en": {"full_moon": "Feel the full moon's pull? Drop a 🌕", "new_moon": "Ready for a fresh start? Drop a 🌑"},
    "it": {"full_moon": "Senti la forza della luna piena? Scrivi un 🌕", "new_moon": "Pronta a ricominciare? Scrivi un 🌑"},
}


def mond_emoji_text(mond: str, sprache: str) -> str:
    bsp = MOND_EMOJI.get(norm(sprache), MOND_EMOJI["en"])[mond]
    name = "Vollmond" if mond == "full_moon" else "Neumond"
    return (f"AUSNAHME HEUTE ({name}): Bei den Reels (Post-Text) und beim Feed-Post darf die Schlussfrage statt einer offenen "
            f"Frage eine sanfte Einladung mit einem Mond-Emoji sein, die zum {name} passt, z. B. „{bsp}“. Nur dieses eine "
            "Emoji, nur am Ende, kein „oszd meg“, kein Markieren. Die Story bleibt ohne.")


def _auftrag(info: dict, sprache: str, bisherige: list[str], zielgruppe: dict | None = None,
             thema: dict | None = None, vorbilder: list[str] | None = None, erkenntnis: str = "",
             anfaenge: list[str] | None = None, zuletzt_motive: list[str] | None = None,
             plattformen: list[str] | None = None) -> dict:
    """Auftrag (System + Frage) und Pruefung eines Tages -- fuer den ganzen Tagesplan und fuer „ein Reel neu schreiben“."""
    tag = date.fromisoformat(info["datum"]) if info.get("datum") else himmel.heute()
    thema = thema or redaktion.wochenthema(tag, info)
    system = SYSTEM_PROMPT.replace("{link_in_bio}", LINK_IN_BIO[sprache]).replace("{cta_regel}", cta_regel(sprache, tag))
    frage = _frage(info, sprache, bisherige, zielgruppe, thema, vorbilder or [], erkenntnis, anfaenge,
                   lebensphasen(tag, reif=nur_facebook(plattformen)), erzaehlform(tag, sprache), zuletzt_motive,
                   publikum_text(plattformen or []), zeiten_text(), zeichen_text(sprache, info),
                   lebensthemen(tag, sprache), "\n\n".join(t for t in (tag_text(tag), dreier_gestern_text(sprache, tag), botschaften_text(sprache), app_reel_text(tag), reel2_text(tag)) if t))
    try:                       # Themen-Pool und Themen-Sperre (themen.py, Auftrag Attila 09.12.)
        frueher_zeilen = db.letzte_texte(sprache, themen.SPERRE_IDEE_TAGE)
    except Exception:  # noqa: BLE001
        frueher_zeilen = []
    frueher = themen.frueher_tipps(frueher_zeilen, tag)
    benutzt = {str((z.get("meta") or {}).get("themen_idee")) for z in frueher_zeilen if (z.get("meta") or {}).get("themen_idee")}
    fmt2 = reel2_format(tag)
    themen_abschnitt, themen_idee = themen.text(tag, info, frueher, benutzt,
                                                fmt2 if fmt2 in THEMEN_FORMATE and not app_funktion(tag) else None)
    if themen_abschnitt:
        frage += "\n\n" + themen_abschnitt
    mond = himmel.mondtag(info)
    if mond:
        frage += "\n\n" + mond_emoji_text(mond, sprache)
    mit_reels = reels_heute(sprache, tag)
    if not mit_reels:
        frage += "\n\n" + OHNE_REELS_TEXT
    zeiten = _posten_zeiten()
    zeitpunkte = veroeffentlichung(tag, zeiten, mit_reels)
    sternstand = ""
    if norm(sprache) == "hu":
        system += "\n\n" + V2_REGELN_HU
        try:
            sternstand = ephemeris.text(zeitpunkte, "hu")
        except Exception as ex:  # noqa: BLE001 -- ohne Nachrechnung bleiben die Himmelsdaten der Engine
            print(f"[Tagesplan] Sternstand: {ex}", flush=True)
        frage += "\n\n" + hagyomany.text(tag) + ("\n\n" + sternstand if sternstand else "")
    fmt_heute = reel2_format(tag)

    def pruefe(p):
        dt = zeitpunkte.get(platz_von(p))
        try:
            astro_neu = ephemeris.befunde(p, dt, sprache)
        except Exception:  # noqa: BLE001
            astro_neu = []
        return (redaktion.pruefe_post(p, sprache) + tageszeit_befunde(p, zeiten) + stil_befunde(p, sprache)
                + zeichen_befunde(p, fmt_heute) + wiederholung_befunde(p, sprache, tag)
                + astro_pruefung.befunde(p, info, sprache) + astro_neu + stil_pruefung.befunde(p, sprache, mondtag=bool(mond))
                + themen.befunde(p, frueher) + hagyomany.befunde(p, sprache)
                + format_pruefung.befunde(p, sprache, fmt_heute, cta_heute(tag)))
    return {"tag": tag, "thema": thema, "system": system, "frage": frage, "frueher": frueher, "themen_idee": themen_idee,
            "mit_reels": mit_reels, "pruefe": pruefe, "sternstand": sternstand, "reel_format": fmt_heute}


def veroeffentlichung(tag: date, zeiten: dict, mit_reels: bool = True) -> dict:
    """Platz -> Zeitpunkt (Budapest/Wien) der Veroeffentlichung, aus den Posten-Einstellungen."""
    plaetze = ("story", "post", "reel", "reel2") if mit_reels else ("story", "post")
    return {k: ephemeris.lokal(tag, zeiten.get(k)) for k in plaetze if zeiten.get(k)}


def pruefe_alle(posts: list[dict], pruefe, sprache: str, reel_format: str | None) -> dict[int, list[str]]:
    """Befunde je Eintrag + Tages-Pruefung (gleiche Schlussfrage, gleiches Hauptzeichen, gleiches Sprichwort …)."""
    for p in posts:
        format_pruefung.fb_reparieren(p)
    out = {i: pruefe(p) for i, p in enumerate(posts)}
    for i, b in format_pruefung.tages_befunde(posts, sprache, reel_format).items():
        out[i] = out.get(i, []) + b
    return out


def schreibe_posts(info: dict, sprache: str, bisherige: list[str], zielgruppe: dict | None = None,
                   thema: dict | None = None, vorbilder: list[str] | None = None, erkenntnis: str = "",
                   anfaenge: list[str] | None = None, zuletzt_motive: list[str] | None = None,
                   plattformen: list[str] | None = None) -> list[dict]:
    """Ein Claude-Aufruf: die vier Eintraege des Tages in einer Sprache. Bei schweren Befunden
    der Qualitaetspruefung (z. B. falsche Sprache, heikle Versprechen) genau ein Korrekturdurchgang."""
    a = _auftrag(info, sprache, bisherige, zielgruppe, thema, vorbilder, erkenntnis, anfaenge, zuletzt_motive, plattformen)
    tag, thema, system, frage, themen_idee, mit_reels, pruefe = (a["tag"], a["thema"], a["system"], a["frage"],
                                                                a["themen_idee"], a["mit_reels"], a["pruefe"])
    # vier ausfuehrliche Eintraege + Denken: grosszuegiges Limit, damit nichts abgeschnitten wird
    posts = _aufbereiten(frage_json(system, frage, SCHEMA, effort="high", max_tokens=48000), sprache, thema["name"], mit_reels)
    alle = lambda ps: pruefe_alle(ps, pruefe, sprache, a["reel_format"])      # noqa: E731
    befunde = alle(posts)
    anzahl = lambda bf: sum(1 for b in bf.values() if hart(b))      # noqa: E731
    if anzahl(befunde):
        hinweis = "\n".join(f"- {posts[i].get('art')}: {'; '.join(b)}" for i, b in befunde.items() if b)
        korrigiert = _aufbereiten(frage_json(
            system, frage + "\n\nDein erster Entwurf hatte diese Probleme, vermeide sie:\n" + hinweis,
            SCHEMA, effort="high", max_tokens=48000), sprache, thema["name"], mit_reels)
        if korrigiert:
            neu = alle(korrigiert)
            if anzahl(neu) <= anzahl(befunde):          # nur nehmen, wenn es nicht schlechter geworden ist
                posts, befunde = korrigiert, neu
    if not posts:
        raise RuntimeError("Claude hat keine Posts geliefert.")
    # Was jetzt noch hart daneben ist (z. B. 2. Reel ohne drei Zeichen, Morgen-Post mit "heute Abend"):
    # nur diesen einen Eintrag gezielt nachbessern lassen, hoechstens zweimal
    for i in range(len(posts)):
        for _ in range(NACHBESSERN_MAX):
            if not hart(befunde[i]):
                break
            try:
                neu = nachbessern(system, frage, posts[i], befunde[i], sprache, thema["name"])
            except Exception as ex:  # noqa: BLE001 -- dann bleibt der Eintrag, wie er ist
                print(f"[Tagesplan] Nachbessern {sprache} {posts[i].get('art')}: {ex}", flush=True)
                break
            if neu:
                posts[i] = neu
                befunde = alle(posts)
    # Muttersprachliches Lektorat (Standard: Ungarisch) -- danach Pruefung neu; bringt es einen harten Fehler
    # zurueck (z. B. die drei Zeichen aus dem Hook entfernt), gilt fuer diesen Eintrag die Fassung davor
    vorher = copy.deepcopy(posts)
    fakten = himmel.als_text(info) + ("\n\n" + a["sternstand"] if a.get("sternstand") else "")
    if lektorat.pruefen(posts, sprache, fakten):
        nachher = alle(posts)
        for i in range(len(posts)):
            if hart(nachher.get(i, [])) and not hart(befunde.get(i, [])):
                posts[i] = vorher[i]
        befunde = alle(posts)
    for p in posts:
        stil_pruefung.feinschliff(p, sprache)     # Gedankenstrich, „…”, Monate klein, passzol (sicher, ohne KI)
        fester_hook(p, sprache, tag)
        hook_wie_text(p)
        format_pruefung.fb_reparieren(p)
    befunde = alle(posts)                         # was im Content Studio steht, ist der Stand nach allen Schritten
    for i, p in enumerate(posts):
        p["_pruefung"] = befunde.get(i) or []
        p["_thema"] = thema["name"]
        p["_themen_idee"] = (themen_idee or {}).get("key")
    return posts


def _aus_zeile(row: dict) -> dict:
    """Gespeicherter Post -> Form, die die Pruefungen erwarten."""
    meta = row.get("meta") or {}
    return {"art": row.get("art"), "titel": row.get("titel") or "", "untertitel": row.get("untertitel") or "",
            "text": row.get("text") or "", "hashtags": (row.get("hashtags") or "").split(),
            "skript": row.get("skript") or {}, "_reel_nr": meta.get("reel_nr"), "_folien": meta.get("folien") or [],
            "fb_beschreibung": meta.get("fb_beschreibung") or "", "musik_tipp": meta.get("musik_tipp") or ""}


NEU_STAND: dict = {}           # post_id -> {"status": "laeuft"|"fertig"|"fehler", "fehler": ...}


def neu_schreiben(post_id: int) -> dict:
    """EINEN Eintrag (z. B. das Nachmittag-Reel) mit den aktuellen Regeln komplett neu schreiben, alles andere bleibt
    (Wunsch Attila 09.12.: „die frühe Reel bleibt, nur das Nachmittag-Reel umschreiben“). Ein Aufruf + Lektorat (~0,10 $)."""
    row = db.lade_post(post_id)
    if not row:
        raise ValueError("Post nicht gefunden.")
    if row.get("status") == "gepostet":
        raise ValueError("Schon gepostet – wird nicht mehr geändert.")
    if row.get("quelle") == "abo":
        raise ValueError("Abo-Beiträge im Bereich „Abo“ neu schreiben.")
    sprache = row.get("sprache") or "hu"
    tag = row.get("geplant_fuer") or himmel.heute()
    info = himmel.aufbereiten(himmel.hole_himmel(tag), tag, sprache)
    a = _auftrag(info, sprache, db.letzte_titel(sprache), _zielgruppe_fuer(sprache), plattformen=publikum_fuer(sprache))
    meta = row.get("meta") or {}
    post = {"art": row.get("art"), "platform": row.get("platform") or "tiktok", "titel": row.get("titel") or "",
            "untertitel": row.get("untertitel") or "", "text": row.get("text") or "",
            "hashtags": (row.get("hashtags") or "").split(), "skript": row.get("skript") or {},
            "_reel_nr": meta.get("reel_nr"), "_bild_punkte": meta.get("bild_punkte") or [],
            "_folien": meta.get("folien") or [], "_motiv": meta.get("motiv") or "",
            "fb_beschreibung": meta.get("fb_beschreibung") or "", "musik_tipp": meta.get("musik_tipp") or ""}
    # Tages-Pruefung gegen die anderen Eintraege dieses Tages (gleiches Sprichwort, gleiches Hauptzeichen …)
    try:
        andere = [_aus_zeile(q) for q in db.lade_posts(von=tag, bis=tag)
                  if q.get("id") != post_id and q.get("sprache") == sprache and q.get("quelle") == "himmel"]
    except Exception:  # noqa: BLE001
        andere = []
    pruefe_einzeln = a["pruefe"]

    def mit_tag(p):
        return pruefe_alle(andere + [p], pruefe_einzeln, sprache, a["reel_format"]).get(len(andere), [])
    a = {**a, "pruefe": mit_tag}
    auftrag = ["Schreib diesen Eintrag KOMPLETT NEU mit neuem Inhalt und neuem Hook – gleiches Format und gleicher Platz, "
               "nach den Regeln WAS WIRKT und nur mit Ereignissen aus den HIMMELSDATEN (der bisherige Text gefiel nicht)."]
    neu = nachbessern(a["system"], a["frage"], post, auftrag, sprache, a["thema"]["name"])
    if not neu:
        raise RuntimeError("Claude hat keinen neuen Eintrag geliefert.")
    befunde = a["pruefe"](neu)
    if hart(befunde):
        besser = nachbessern(a["system"], a["frage"], neu, befunde, sprache, a["thema"]["name"])
        if besser:
            neu, befunde = besser, a["pruefe"](besser)
    vorher = copy.deepcopy(neu)
    fakten = himmel.als_text(info) + ("\n\n" + a["sternstand"] if a.get("sternstand") else "")
    if lektorat.pruefen([neu], sprache, fakten) and hart(a["pruefe"](neu)) and not hart(befunde):
        neu = vorher
    stil_pruefung.feinschliff(neu, sprache)
    fester_hook(neu, sprache, tag)
    hook_wie_text(neu)
    format_pruefung.fb_reparieren(neu)
    felder = {"titel": neu.get("titel") or row.get("titel"), "untertitel": neu.get("untertitel") or "",
              "text": neu.get("text") or "", "hashtags": " ".join(neu.get("hashtags") or []) if isinstance(neu.get("hashtags"), list)
              else (neu.get("hashtags") or ""), "skript": neu.get("skript") or row.get("skript") or {}}
    gespeichert = db.aendere_post(post_id, felder)
    db.setze_meta(post_id, "pruefung", a["pruefe"](neu))
    for feld in ("fb_beschreibung", "musik_tipp"):
        if str(neu.get(feld) or "").strip():
            db.setze_meta(post_id, feld, str(neu[feld]).strip())
    if neu.get("_lektorat"):
        db.setze_meta(post_id, "lektorat", neu["_lektorat"])
    return gespeichert


def neu_schreiben_im_hintergrund(post_id: int) -> dict:
    if (NEU_STAND.get(post_id) or {}).get("status") == "laeuft":
        return NEU_STAND[post_id]
    NEU_STAND[post_id] = {"status": "laeuft", "start": time.time()}

    def lauf():
        try:
            neu_schreiben(post_id)
            NEU_STAND[post_id] = {"status": "fertig"}
        except Exception as ex:  # noqa: BLE001
            NEU_STAND[post_id] = {"status": "fehler", "fehler": str(ex)[:300]}
            print(f"[Tagesplan] Neu schreiben {post_id}: {ex}", flush=True)
    threading.Thread(target=lauf, daemon=True).start()
    return NEU_STAND[post_id]


NACHBESSERN_MAX = 2


def hart(befunde: list[str]) -> bool:
    """Befunde, die einen neuen Versuch rechtfertigen (ohne das Posten zu blockieren, ausser redaktion.schwer)."""
    return redaktion.schwer(befunde) or redaktion.leer(befunde) or any(
        x.startswith((TAGESZEIT, STIL, ZEICHEN_FEHLT, ZEICHEN_WIEDERHOLT, astro_pruefung.ASTRO, format_pruefung.FORMAT))
        for x in befunde)


def nachbessern(system: str, frage: str, post: dict, befunde: list[str], sprache: str, thema_name: str) -> dict | None:
    """Ein einzelner Eintrag wird gezielt ueberarbeitet (kleiner, guenstiger Aufruf)."""
    item = SCHEMA["properties"]["posts"]["items"]
    schema = {"type": "object", "properties": {"post": item}, "required": ["post"], "additionalProperties": False}
    roh = {k: v for k, v in post.items() if not k.startswith("_") and k != "sprache"}
    roh["skript"] = post.get("skript") or {"hook": "", "szenen": [], "einblendungen": [], "schluss": ""}
    roh["bild_punkte"], roh["folien"], roh["motiv"] = post.get("_bild_punkte") or [], post.get("_folien") or [], post.get("_motiv") or ""
    welcher = "das ZWEITE Reel des Tages" if post.get("_reel_nr") == 2 else f"der Eintrag „{post.get('art')}“"
    auftrag = (f"\n\nÜberarbeite jetzt NUR {welcher}. Er hat diese Probleme – behebe sie vollständig und behalte alles "
               "andere (Thema, Ton, Länge, Sprache) bei:\n- " + "\n- ".join(befunde)
               + "\n\nDer Eintrag bisher (JSON):\n" + json.dumps(roh, ensure_ascii=False))
    d = frage_json(system, frage + auftrag, schema, effort="medium", max_tokens=16000)
    neu = _aufbereiten({"posts": [d.get("post") or {}]}, sprache, thema_name)
    if not neu or neu[0].get("art") != post.get("art"):
        return None
    if post.get("_reel_nr"):
        neu[0]["_reel_nr"] = post["_reel_nr"]
    return neu[0]


def _zielgruppe_fuer(sprache: str) -> dict | None:
    """Das Profil fuer diese Sprache; ein Datenbankfehler hier soll den Tagesplan nicht stoppen."""
    try:
        zeilen = db.lade_zielgruppen(limit=50)
        wahl = zielgruppen_je_sprache(zeilen).get(sprache)
        return next((z for z in zeilen if wahl and z["id"] == wahl["id"]), None)
    except Exception as e:
        print(f"[Tagesplan] Zielgruppe nicht geladen: {e}", flush=True)
        return None


def erstelle(sprache: str, *, tag: date | None = None, erzwingen: bool = False, manuell: bool = False) -> dict:
    """Erstellt den Tagesplan fuer eine Sprache (falls noch nicht vorhanden)."""
    sprache = norm(sprache)
    tag = tag or himmel.heute()
    if not db.beanspruche_tagesplan(tag, sprache, erzwingen=erzwingen, manuell=manuell):
        return {"sprache": sprache, "status": "schon_da"}
    try:
        # Bei "Alle neu erstellen" werden die alten Entwuerfe erst NACH dem erfolgreichen Schreiben ersetzt --
        # geht das Schreiben schief, bleiben sie erhalten (vorher waren sie dann einfach weg)
        info = himmel.aufbereiten(himmel.hole_himmel(tag), tag, sprache)
        zielgruppe = _zielgruppe_fuer(sprache)
        thema = redaktion.wochenthema(tag, info)
        try:
            bewertet = redaktion.bewerte(db.lade_post)
        except Exception:
            bewertet = []
        # gleicher Tag und gleiche Sprache -> gleiche Wahl (auch beim Neu-Erstellen nachvollziehbar)
        redaktion.selbsttest(thema, bewertet, random.Random(f"{tag.isoformat()}-{sprache}"))
        vorbilder = redaktion.gut_angekommen(db.lade_post, sprache, bewertet=bewertet)
        erkenntnis = redaktion.erkenntnis_text(redaktion.erkenntnisse(bewertet), thema["name"])
        try:
            anfaenge = db.letzte_anfaenge(sprache)
        except Exception:
            anfaenge = []
        try:
            zuletzt_motive = db.letzte_motive(sprache)
        except Exception:
            zuletzt_motive = []
        plattformen = publikum_fuer(sprache)
        posts = schreibe_posts(info, sprache, db.letzte_titel(sprache), zielgruppe, thema, vorbilder, erkenntnis,
                               anfaenge, zuletzt_motive, plattformen)
        if erzwingen:
            db.loesche_tagesplan_entwuerfe(tag, sprache)
            # was schon gepostet ist (oder gerade rausgeht), bleibt -- fuer diesen Platz keinen zweiten Entwurf anlegen
            belegt = {(q.get("art"), (q.get("meta") or {}).get("reel_nr") == 2)
                      for q in db.lade_posts(von=tag, bis=tag) if q.get("sprache") == sprache and q.get("quelle") == "himmel"}
            posts = [p for p in posts if (p.get("art"), p.get("_reel_nr") == 2) not in belegt]
        try:   # Serien-Nummer: der wievielte Post dieses Formats in dieser Sprache (z. B. "Ritual · Folge 12")
            folge = None if thema["name"].startswith("Großes Ereignis") else db.zaehle_format(sprache, thema["name"], tag) + 1
        except Exception:
            folge = None
        gespeichert = []
        # Symbole: heute jedes nur einmal; die von gestern/vorgestern moeglichst auch nicht (wenn genug andere passen)
        heute_motive: set[str] = set()
        for nr, p in enumerate(posts):
            meta = himmel.bild_meta(info) | {"thema": p.pop("_thema"), "pruefung": p.pop("_pruefung"),
                                             "hook_stil": thema["hook_stil"]["schluessel"],
                                             "aufforderung": thema["aufforderung"]["schluessel"]}
            if p.get("_themen_idee"):
                meta["themen_idee"] = p["_themen_idee"]
            p.pop("_themen_idee", None)
            korrigiert = p.pop("_lektorat", [])
            if korrigiert:
                meta["lektorat"] = korrigiert   # vom Sprach-Lektorat geaendert (alt → neu)
            punkte = p.pop("_bild_punkte", [])
            if punkte:
                meta["bild_punkte"] = punkte
            for feld in ("fb_beschreibung", "musik_tipp"):       # Content Studio v2: eigene Felder im Editor
                wert = str(p.pop(feld, "") or "").strip()
                if wert:
                    meta[feld] = wert
            folien = p.pop("_folien", [])
            if folien:
                meta["folien"] = folien
            if folge:
                meta["folge"] = folge
            if p.pop("_reel_nr", None) == 2:
                meta["reel_nr"] = 2               # zweites Reel des Tages (eigene Uhrzeit beim Posten)
                meta["reel_format"] = reel2_format(tag)      # Format je Wochentag (Optik im Video)
                if app_funktion(tag):
                    meta["app_reel"] = app_funktion(tag)[0]   # woechentliches App-Reel (Funktion der Woche)
            if thema.get("variante"):
                meta["variante"] = thema["variante"]
            if zielgruppe:
                meta["zielgruppe"] = zielgruppe["bereich"]
            meta["motiv"] = symbole.waehle(p.pop("_motiv", None), meta["thema"], tag.toordinal(), p.get("art"), nr,
                                           meiden=heute_motive | set(zuletzt_motive[:8]))
            heute_motive.add(meta["motiv"])
            gespeichert += db.speichere_posts([p], quelle="himmel", geplant_fuer=tag, meta=meta)
            if p.get("art") == "reel" and gespeichert:   # Hintergrund gleich festlegen (im Content Studio sichtbar)
                try:
                    import reel
                    reel.hintergrund_merken(gespeichert[-1])
                except Exception as ex:  # noqa: BLE001
                    print(f"[Tagesplan] Hintergrund: {ex}", flush=True)
        db.tagesplan_fertig(tag, sprache, info)
        print(f"[Tagesplan] {tag} {sprache}: {len(gespeichert)} Posts", flush=True)
        return {"sprache": sprache, "status": "fertig", "posts": len(gespeichert)}
    except Exception as e:
        db.tagesplan_fehler(tag, sprache, str(e))
        print(f"[Tagesplan] {tag} {sprache}: FEHLER {e}", flush=True)
        return {"sprache": sprache, "status": "fehler", "fehler": str(e)}


def erstelle_im_hintergrund(liste: list[str], *, erzwingen: bool = False) -> None:
    """Fuer den Knopf im Dashboard: laeuft weiter, waehrend die Seite den Stand abfragt."""
    def lauf():
        for s in liste:
            erstelle(s, erzwingen=erzwingen, manuell=True)
    threading.Thread(target=lauf, name="tagesplan-knopf", daemon=True).start()


_vorplanen_sperre = threading.Lock()


def vorplanen(tage: int = 7, liste: list[str] | None = None) -> dict:
    """Die naechsten Tage (ab morgen) im Hintergrund vorplanen, Tag fuer Tag, damit jeder Tag
    die Ueberschriften der Vortage kennt. Schon erstellte Tage kosten nichts (werden uebersprungen)."""
    tage = max(1, min(int(tage), 14))
    liste = liste or sprachen()
    erster = himmel.heute() + timedelta(days=1)
    daten = [erster + timedelta(days=i) for i in range(tage)]
    if not _vorplanen_sperre.acquire(blocking=False):
        return {"gestartet": False, "grund": "Vorplanen läuft bereits."}

    def lauf():
        try:
            for tag in daten:
                for s in liste:
                    erstelle(s, tag=tag, manuell=True)
        finally:
            _vorplanen_sperre.release()
    threading.Thread(target=lauf, name="tagesplan-vorplanen", daemon=True).start()
    return {"gestartet": True, "von": daten[0].isoformat(), "bis": daten[-1].isoformat(), "sprachen": liste}


def pruefe_faellige(jetzt_stunde: int | None = None) -> list[dict]:
    """Einmal pro Durchlauf des Zeitplans: fehlende Tagesplaene von heute und morgen erstellen.
    Morgen wird schon heute geschrieben -- so bleibt ein ganzer Abend Zeit zum Pruefen und Stoppen."""
    if not automatisch():
        return []
    stunde = jetzt_stunde if jetzt_stunde is not None else himmel.stunde_jetzt()
    if stunde < startstunde():
        return []
    heute = himmel.heute()
    return [erstelle(s, tag=t) for t in (heute, heute + timedelta(days=1)) for s in sprachen()]


def zeitplan_starten(intervall_sekunden: int = 600) -> None:
    """Hintergrund-Schleife: alle 10 Minuten nachsehen, ob der Tagesplan fehlt."""
    def schleife():
        time.sleep(20)  # dem Start Zeit lassen (Datenbank, Healthcheck)
        while True:
            try:
                pruefe_faellige()
            except Exception as e:
                print(f"[Tagesplan] Zeitplan-Fehler: {e}", flush=True)
            time.sleep(intervall_sekunden)
    threading.Thread(target=schleife, name="tagesplan-zeitplan", daemon=True).start()
