"""
stil_pruefung.py -- feste Stil- und Formatregeln aus dem Auftrag von Attila (09.12.2026), ohne KI-Kosten.

- befunde(post, sprache): Floskeln, sinnlose Mini-Rituale, Kommentar-Koeder, „Link a bióban“, Zahl im Hook ohne
  nummerierte Einblendungen, erstes Reel nicht genau 3 Einblendungen bzw. zu lang, Doppel-Suffix, „írd le egy“.
  Alle Befunde beginnen mit tagesplan.STIL ("Stil") und loesen den Korrekturdurchgang aus.
- feinschliff(post, sprache): sichere automatische Korrekturen (Gedankenstrich, ungarische Anfuehrungszeichen,
  Monatsnamen klein mitten im Satz, „passzol“, „egy kicsivel több“).
"""
from __future__ import annotations

import re

STIL = "Stil"

_FLOSKELN = {
    "hu": r"apró öröm vár|ma ragyogsz|bátrabban döntesz|figyelj a szíved hangjára|a csillagok (?:melletted|neked) állnak",
    "de": r"kleine Freude wartet|heute strahlst du|hör auf dein Herz|die Sterne stehen gut",
    "en": r"a small joy awaits|you shine today|listen to your heart|the stars are aligned",
    "it": r"una piccola gioia ti aspetta|oggi brilli|ascolta il tuo cuore",
}
_MINI_RITUAL = {
    "hu": r"nézz ki az ablakon|igyál (?:meg )?egy pohár vizet|vegyél (?:három|3|egy) mély levegőt",
    "de": r"schau aus dem Fenster|trink ein Glas Wasser|atme (?:dreimal|drei Mal) tief",
    "en": r"look out of the window|drink a glass of water|take (?:three|3) deep breaths",
    "it": r"guarda fuori dalla finestra|bevi un bicchiere d'acqua|fai (?:tre|3) respiri profondi",
}
# Koeder zum Kommentieren, die Facebook bestraft; „Link in Bio“ gibt es auf Facebook nicht
_KOEDER = {
    "hu": r"írj (?:egy |le egy )?\S{0,3}[☀-➿\U0001F300-\U0001FAFF]|küldj egy|jelöld meg|link a bióban|link a profilunkban",
    "de": r"schreib (?:ein|einen) \S{0,3}[☀-➿\U0001F300-\U0001FAFF]|markiere (?:eine|einen|jemanden)",
    "en": r"(?:type|drop) (?:a |an )?\S{0,3}[☀-➿\U0001F300-\U0001FAFF]|tag (?:a friend|someone)",
    "it": r"scrivi (?:un |una )?\S{0,3}[☀-➿\U0001F300-\U0001FAFF]|tagga",
}
_ZAHL_IM_HOOK = {
    "hu": r"\b(?:[2-9]|két|kettő|három|négy|öt|hat|hét)\s+(?:dolog|dolgot|jel|jelet|lépés|tipp|kérdés|ok|szokás|titok|"
          r"mondat|szó|perc|apró)\w*",
    "de": r"\b(?:[2-9]|zwei|drei|vier|fünf)\s+(?:Dinge?|Zeichen|Schritte?|Tipps?|Fragen?|Gründe?|Gewohnheiten|Geheimnisse?)\b",
    "en": r"\b(?:[2-9]|two|three|four|five)\s+(?:things?|signs?|steps?|tips?|questions?|reasons?|habits?|secrets?)\b",
    "it": r"\b(?:[2-9]|due|tre|quattro|cinque)\s+(?:cose|segni|passi|consigli|domande|motivi|segreti)\b",
}
_NUMMERIERT = re.compile(r"^\s*(?:[1-9][.)]|[1-9]️?⃣)")
_DOPPEL_SUFFIX = re.compile(r"\w+(?:eded|adad|odod|öded)(?:del|dal|et|at|ot|nek|nak|ben|ban)\b", re.IGNORECASE)
_HATAROZOTT_EGY = re.compile(r"\b(?:írd|mondd|tedd|küldd|nézd|keresd|hívd|kérd|vedd|add)\s+(?:le |meg |el |ki |fel |be )?egy\b",
                             re.IGNORECASE)
EINBLENDUNG_MAX = 70          # Auftrag: "max. ca. 60 Zeichen" -- etwas Luft, damit nicht jedes Wort zaehlt


def _alles(post: dict) -> str:
    sk = post.get("skript") or {}
    teile = [post.get("titel"), post.get("untertitel"), post.get("text"), sk.get("hook"), sk.get("schluss")]
    teile += list(sk.get("einblendungen") or []) + [str(x) for x in post.get("_bild_punkte") or []]
    teile += [f"{f.get('titel') or ''} {f.get('text') or ''}" for f in post.get("_folien") or [] if isinstance(f, dict)]
    return "\n".join(str(t) for t in teile if t)


def befunde(post: dict, sprache: str, reel_format: str | None = None, mondtag: bool = False) -> list[str]:
    s = sprache if sprache in _FLOSKELN else "en"
    text = _alles(post)
    out = []
    for muster, was in ((_FLOSKELN[s], "Floskel"), (_MINI_RITUAL[s], "sinnloses Mini-Ritual"), (_KOEDER[s], "Köder/Link-Hinweis")):
        m = re.search(muster, text, re.IGNORECASE)
        if m and mondtag and was.startswith("Köder") and re.search("[🌕🌑]", m.group(0)):
            m = None                       # Voll-/Neumond: „írj egy 🌕-t“ ist erlaubt (Wunsch Attila 19.12.)
        if m:
            out.append(f"{STIL}: {was} „{m.group(0)}“ – durch ein konkretes Alltagsbild bzw. eine echte Frage ersetzen")
    if s == "hu":
        m = _DOPPEL_SUFFIX.search(text)
        if m:
            out.append(f"{STIL}: doppeltes Suffix „{m.group(0)}“ – nur ein Personalsuffix")
        m = _HATAROZOTT_EGY.search(text)
        if m:
            out.append(f"{STIL}: „{m.group(0)}“ – mit „egy“ unbestimmt konjugieren („írj le egy tervet“)")
    sk = post.get("skript") or {}
    zeilen = [z for z in sk.get("einblendungen") or [] if str(z).strip()]
    erstes_reel = post.get("art") == "reel" and post.get("_reel_nr") != 2 and (post.get("meta") or {}).get("reel_nr") != 2
    if erstes_reel and zeilen:
        if len(zeilen) != 3:
            out.append(f"{STIL}: erstes Reel hat {len(zeilen)} Einblendungen – genau 3")
        lang = [z for z in zeilen if len(z) > EINBLENDUNG_MAX]
        if lang:
            out.append(f"{STIL}: Einblendung zu lang ({len(lang[0])} Zeichen, höchstens ~60): „{lang[0][:50]}…“")
        m = re.search(_ZAHL_IM_HOOK[s], sk.get("hook") or "", re.IGNORECASE)
        if m and not all(_NUMMERIERT.match(z) for z in zeilen):
            out.append(f"{STIL}: Hook verspricht „{m.group(0)}“ – die Dinge nummeriert zeigen („1. …“, „2. …“, „3. …“)")
    return out


# ---------------------------------------------------------------------------
# sichere automatische Korrekturen
# ---------------------------------------------------------------------------
_MONATE_HU = "január|február|március|április|május|június|július|augusztus|szeptember|október|november|december"


def _schliff_hu(t: str) -> str:
    t = re.sub(r"(?<=\S) - (?=\S)", " – ", t)                                  # Gedankenstrich
    t = re.sub(r'"([^"\n]{1,200})"', "„\\1”", t)                               # ungarische Anfuehrungszeichen
    t = re.sub(r"„([^”\n]{1,200})“", "„\\1”", t)                               # deutsches Schlusszeichen
    t = re.sub(rf"(?<=[^.!?…\n]\s)({_MONATE_HU.title()})\b", lambda m: m.group(1).lower(), t)
    t = re.sub(r"\bpassol(\w*)", r"passzol\1", t)
    t = re.sub(r"\bPassol(\w*)", r"Passzol\1", t)
    t = re.sub(r"\begy kicsit (több|kevesebb|jobb|könnyebb|bátrabb|nyugodtabb|közelebb)", r"egy kicsivel \1", t)
    return t


def _anwenden(wert, f):
    if isinstance(wert, str):
        return f(wert)
    if isinstance(wert, list):
        return [_anwenden(w, f) for w in wert]
    if isinstance(wert, dict):
        return {k: _anwenden(v, f) for k, v in wert.items()}
    return wert


def feinschliff(post: dict, sprache: str) -> dict:
    """Wendet die sicheren Korrekturen auf alle sichtbaren Texte an (aendert den Post an Ort und Stelle)."""
    if sprache != "hu":
        return post
    for k in ("titel", "untertitel", "text", "skript", "_bild_punkte", "_folien"):
        if post.get(k):
            post[k] = _anwenden(post[k], _schliff_hu)
    return post
