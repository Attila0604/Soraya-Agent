"""
astro_pruefung.py -- Himmelsdaten fuer den Auftrag und feste Pruefung der Astrologie im fertigen Text (Dezember 2026).

Grund (Auftrag Attila 09.12.): Die KI erfand Winkel („Mars és Jupiter összefog“, „a Vénusz két oldalról kényeztet“,
„ma újhold van a Bakban“). Ein Teil kam von uns: Die Engine meldete Winkel mit bis zu 8 Grad Orbis. Seit 09.12.
liefert /sky unter "ereignisse" nur enge, exakt berechnete Ereignisse mit Uhrzeit (Ortszeit Budapest).

- himmelsdaten_text(info): der HIMMELSDATEN-Block fuer Auftrag und Lektorat
- befunde(post, info, sprache): Code-Pruefung -- nennt ein Satz zwei Planeten mit einem Winkel-Wort, muss es den
  Winkel (passender Art) wirklich geben; „ma újhold van“ nur am Tag des Neumonds; Mondereignisse nie „ritka“.
  Befunde beginnen mit ASTRO und loesen den Korrekturdurchgang aus (tagesplan.hart).
"""
from __future__ import annotations

import re
from datetime import date, datetime

from sprachen import planet, zeichen

ASTRO = "Astrologie"
ART_DE = {"conjunction": "Konjunktion (treffen sich, gleiche Stelle)", "sextile": "Sextil (harmonisch)",
          "trine": "Trigon (harmonisch)", "square": "Quadrat (Spannung)", "opposition": "Opposition (stehen sich gegenüber)"}
PHASE_DE = {"new_moon": "Neumond", "first_quarter": "Erstes Viertel", "full_moon": "Vollmond", "last_quarter": "Letztes Viertel"}
HERRSCHER = [("Ari", "Mars"), ("Tau", "Venus"), ("Gem", "Mercury"), ("Can", "Moon"), ("Leo", "Sun"), ("Vir", "Mercury"),
             ("Lib", "Venus"), ("Sco", "Pluto", "Mars"), ("Sag", "Jupiter"), ("Cap", "Saturn"), ("Aqu", "Uranus", "Saturn"),
             ("Pis", "Neptune", "Jupiter")]


def _zeit(iso: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(iso) if iso else None
    except ValueError:
        return None


def _wann(iso: str | None, tag: date, sprache: str) -> str:
    z = _zeit(iso)
    if not z:
        return "über mehrere Tage"
    d = (z.date() - tag).days
    tagname = {0: "heute", 1: "morgen", -1: "gestern", 2: "übermorgen"}.get(d, z.strftime("%d.%m."))
    return f"{tagname} {z.strftime('%H:%M')}"


def himmelsdaten_text(info: dict) -> str:
    """Der HIMMELSDATEN-Block (deutsch beschriftet, Namen in der Zielsprache)."""
    e = info.get("ereignisse") or {}
    if not e:
        return ""
    sprache = info.get("sprache") or "de"
    tag = date.fromisoformat(e.get("tag") or info["datum"])
    p = lambda k: planet(k, sprache)       # noqa: E731
    z = lambda k: zeichen(k, sprache)      # noqa: E731
    zeilen = ["HIMMELSDATEN (genau berechnet, Uhrzeiten = Ortszeit Budapest/Wien). Erwähne NUR Ereignisse aus diesem "
              "Block. Erfinde keine Winkel, Begegnungen oder Mondphasen: Zwei Planeten, die hier nicht zusammen stehen, "
              "haben heute KEINE Verbindung."]
    if e.get("aspekte"):
        zeilen.append("Winkel zwischen Planeten (eng, höchstens 1,5°):")
        zeilen += [f"- {p(a['a'])} {ART_DE.get(a['aspect'], a['aspect'])} {p(a['b'])} – exakt {_wann(a.get('exakt'), tag, sprache)}"
                   for a in e["aspekte"]]
    else:
        zeilen.append("Winkel zwischen Planeten: heute KEINER (also auch keinen erwähnen).")
    if e.get("mond_aspekte"):
        zeilen.append("Der Mond heute (exakt um):")
        zeilen += [f"- {_wann(a['exakt'], tag, sprache)}: {p('Moon')} {ART_DE.get(a['aspect'], a['aspect'])} {p(a['b'])}"
                   for a in e["mond_aspekte"]]
    if e.get("phasen"):
        zeilen.append("Mondphasen:")
        zeilen += [f"- {PHASE_DE.get(x['phase'], x['phase'])}: {_wann(x['exakt'], tag, sprache)}, Mond im Zeichen {z(x['zeichen'])}"
                   for x in e["phasen"]]
    if e.get("ingress"):
        zeilen.append("Zeichenwechsel:")
        zeilen += [f"- {_wann(x['exakt'], tag, sprache)}: {p(x['planet'])} wechselt in {z(x['zeichen'])}"
                   + (" (rückläufig zurück)" if x.get("rueck") else "") for x in e["ingress"]]
    if e.get("stationen"):
        zeilen.append("Stationen (Planet bleibt scheinbar stehen und wechselt die Richtung):")
        zeilen += [f"- {_wann(x['exakt'], tag, sprache)}: {p(x['planet'])} wird "
                   + ("wieder direktläufig" if x["art"] == "direkt" else "rückläufig") + f" ({z(x['zeichen'])})"
                   for x in e["stationen"]]
    zeilen.append(
        "WÖRTER: „treffen sich / összeér / találkozik“ NUR bei Konjunktion. Sextil/Trigon = harmonische Verbindung "
        "(„harmonikus kapcsolatba kerül“). Quadrat = Spannung, Opposition = stehen sich gegenüber. Keine Fachwörter "
        "(Quadrat, Trigon, retrográd, 8. Haus) – in Alltagsworten erklären, einen Planeten einmal kurz vorstellen "
        "(„a Vénusz, a szerelem bolygója“). Planeten am Himmel heißen „a Nap“, „a Hold“, „a Vénusz“ – „Napod, Holdad, "
        "Vénuszod“ bedeutet den GEBURTS-Planeten der Leserin und ist hier falsch. Häuser nur umschreiben "
        "(„a kapcsolataidban“, „a pénz területén“), nie „7. ház“.")
    zeilen.append(
        "ZEIT: Ist ein Ereignis vor der Uhrzeit des Posts schon vorbei, schreib in der Vergangenheit („ma hajnalban "
        "újhold született“); kommt es danach: „ma este“, „holnap“. „Ma újhold/telihold van“ nur am Tag des exakten "
        "Ereignisses. Mondphasen kommen jeden Monat – nie „selten/ritka“ oder „ekkora erővel ritkán“.")
    zeilen.append("Herrscher: " + ", ".join(f"{z(h[0])} → {p(h[1])}" + (f" (traditionell {p(h[2])})" if len(h) > 2 else "")
                                            for h in HERRSCHER))
    return "\n".join(zeilen)


# ---------------------------------------------------------------------------
# Pruefung im Code
# ---------------------------------------------------------------------------
_NAMEN = {
    "hu": {"Sun": r"Nap", "Moon": r"Hold", "Mercury": r"Merkúr", "Venus": r"Vénusz", "Mars": r"Mars", "Jupiter": r"Jupiter",
           "Saturn": r"Szaturnusz", "Uranus": r"Uránusz", "Neptune": r"Neptunusz", "Pluto": r"Plútó"},
    "de": {"Sun": r"Sonne", "Moon": r"Mond", "Mercury": r"Merkur", "Venus": r"Venus", "Mars": r"Mars", "Jupiter": r"Jupiter",
           "Saturn": r"Saturn", "Uranus": r"Uranus", "Neptune": r"Neptun", "Pluto": r"Pluto"},
    "en": {"Sun": r"Sun", "Moon": r"Moon", "Mercury": r"Mercury", "Venus": r"Venus", "Mars": r"Mars", "Jupiter": r"Jupiter",
           "Saturn": r"Saturn", "Uranus": r"Uranus", "Neptune": r"Neptune", "Pluto": r"Pluto"},
    "it": {"Sun": r"Sole", "Moon": r"Luna", "Mercury": r"Mercurio", "Venus": r"Venere", "Mars": r"Marte", "Jupiter": r"Giove",
           "Saturn": r"Saturno", "Uranus": r"Urano", "Neptune": r"Nettuno", "Pluto": r"Plutone"},
}
# "dein Mond", "Holdad", "your Moon": der Geburtsplanet der Leserin -- laesst sich nicht pruefen, zaehlt nicht
_EIGEN_DAVOR = {"de": r"(?:dein|deine|deinen|deinem|deiner)\s+$", "en": r"your\s+$", "it": r"(?:tuo|tua|il tuo|la tua)\s+$", "hu": r"$^"}
_WORT = {
    "konj": {"hu": r"összeér|találkoz|összefog|egyesül|egymás mellett|kéz a kézben|együtt áll|összefonód|összekapcsolód|egy helyen áll",
             "de": r"\btreffen\b|\btrifft\b|vereint|verbünd|Seite an Seite|Konjunktion|vereinig",
             "en": r"\bmeets?\b|\bjoins?\b|\bunites?\b|team(?:s)? up|conjunct",
             "it": r"incontr|si uniscono|si unisce|congiun"},
    "harm": {"hu": r"harmonikus|harmóniá|szép kapcsolat|támogat|kényeztet|kedvez|összhang",
             "de": r"harmon|unterstütz|Trigon|Sextil|verwöhn",
             "en": r"harmon|support|\btrines?\b|sextile|pamper",
             "it": r"armon|sostien|trigon|sestil"},
    "spann": {"hu": r"feszül|feszült|szemben áll|ütköz|összeütköz|kihív|súrlód|szembenáll",
              "de": r"Spannung|gegenüber|Quadrat|Opposition|reib",
              "en": r"tension|clash|oppos|\bsquares?\b",
              "it": r"tension|oppos|quadratur|scontr"},
}
_PASST = {"konj": {"conjunction"}, "harm": {"sextile", "trine", "conjunction"}, "spann": {"square", "opposition"}}
_NEU = {"hu": r"új ?hold", "de": r"Neumond", "en": r"new moon", "it": r"luna nuova|novilunio"}
_VOLL = {"hu": r"telihold", "de": r"Vollmond", "en": r"full moon", "it": r"luna piena|plenilunio"}
_HEUTE = {"hu": r"\bma\b|\bmost\b", "de": r"\bheute\b", "en": r"\btoday\b|\btonight\b", "it": r"\boggi\b|\bstasera\b"}
_MORGEN = {"hu": r"\bholnap\b", "de": r"\bmorgen\b", "en": r"\btomorrow\b", "it": r"\bdomani\b"}
# zeigt, dass der Satz nicht "heute ist Neumond" behauptet (vorbei, kommt, naht ...)
_NICHT_JETZT = {"hu": r"született|volt|óta|után|előtt|közeled|jön|érkez|holnap|tegnap|múlt|nyomán|hatás",
                "de": r"war\b|seit|nach dem|vor dem|naht|kommt|morgen|gestern|nachwirk",
                "en": r"\bwas\b|since|after|before|approach|coming|tomorrow|yesterday",
                "it": r"\bera\b|dopo|prima|arriva|domani|ieri"}
_SELTEN = {"hu": r"\britk[aá]\w*", "de": r"\bselten\w*", "en": r"\brare(?:ly)?\b", "it": r"\brar[oaie]\b|raramente"}
_MOND_WORT = {"hu": r"hold|Hold", "de": r"Mond", "en": r"moon", "it": r"luna"}


def _texte(post: dict) -> str:
    sk = post.get("skript") or {}
    teile = [post.get("titel"), post.get("untertitel"), post.get("text"), sk.get("hook")] + list(sk.get("einblendungen") or [])
    teile += [str(x) for x in (post.get("_bild_punkte") or [])]
    teile += [f"{f.get('titel') or ''}. {f.get('text') or ''}" for f in (post.get("_folien") or []) if isinstance(f, dict)]
    return "\n".join(str(t) for t in teile if t)


def _saetze(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?…])\s+|\n+", text) if s.strip()]


def planeten_im_satz(satz: str, sprache: str) -> set[str]:
    """Planeten am Himmel in einem Satz (ohne „dein Mond“, „Holdad“, „Napod“ = Geburtsplanet)."""
    s = sprache if sprache in _NAMEN else "de"
    gefunden = set()
    for key, name in _NAMEN[s].items():
        flags = 0 if s in ("hu", "de") else re.IGNORECASE      # hu: „nap“ = Tag, nur gross = Sonne
        for m in re.finditer(rf"\b{name}(\w*)", satz, flags):
            endung = m.group(1)
            besitz = r"^d" if name[-1] in "óoaeiu" else r"^[oaeöá]d"      # Plútód / Napod, Holdad (nicht Holddal)
            if s == "hu" and re.match(besitz, endung):
                continue          # Napod, Holdad, Vénuszod, Holdadat ... = Geburtsplanet
            if s == "hu" and key == "Sun" and endung and endung[0] in "ij":
                continue          # Napi, Napja (Tag) -- nicht die Sonne
            if re.search(_EIGEN_DAVOR[s], satz[:m.start()], re.IGNORECASE):
                continue
            gefunden.add(key)
    return gefunden


def _gueltige(info: dict) -> list[dict]:
    e = info.get("ereignisse") or {}
    out = [dict(a) for a in e.get("aspekte") or []] + [dict(a) for a in e.get("mond_aspekte") or []]
    tag = date.fromisoformat(e.get("tag") or info["datum"])
    for x in e.get("phasen") or []:              # Neu-/Vollmond = Sonne und Mond treffen sich / stehen sich gegenueber
        z = _zeit(x.get("exakt"))
        if z and abs((z.date() - tag).days) <= 1 and x["phase"] in ("new_moon", "full_moon"):
            out.append({"a": "Sun", "b": "Moon", "aspect": "conjunction" if x["phase"] == "new_moon" else "opposition"})
    return out


def befunde(post: dict, info: dict, sprache: str) -> list[str]:
    e = info.get("ereignisse")
    if not e:
        return []          # alte Engine ohne Ereignisse: nichts pruefen (lieber nichts als falsch)
    s = sprache if sprache in _NAMEN else "de"
    tag = date.fromisoformat(e.get("tag") or info["datum"])
    gueltig = _gueltige(info)
    out: list[str] = []
    for satz in _saetze(_texte(post)):
        kurz = satz if len(satz) <= 140 else satz[:137] + "…"
        # 1) zwei Planeten + Winkel-Wort -> den Winkel muss es geben
        pl = planeten_im_satz(satz, s)
        if len(pl) >= 2:
            for art, woerter in _WORT.items():
                if not re.search(woerter[s], satz, re.IGNORECASE):
                    continue
                paare = [(a, b) for a in pl for b in pl if a < b]
                treffer = [g for g in gueltig for a, b in paare if {g["a"], g["b"]} == {a, b}]
                if not treffer:
                    namen = " und ".join(planet(k, s) for k in sorted(pl))
                    out.append(f"{ASTRO}: „{kurz}“ – zwischen {namen} gibt es laut HIMMELSDATEN heute keinen Winkel. "
                               "Nur Ereignisse aus den HIMMELSDATEN nennen.")
                elif not any(g["aspect"] in _PASST[art] for g in treffer):
                    echt = ", ".join(f"{planet(g['a'], s)}–{planet(g['b'], s)}: {ART_DE[g['aspect']]}" for g in treffer)
                    out.append(f"{ASTRO}: „{kurz}“ – das Wort passt nicht zum echten Winkel ({echt}). "
                               "„összeér/találkozik/treffen sich“ nur bei Konjunktion, „harmonisch“ nur bei Sextil/Trigon.")
                break
        # 2) "heute ist Neumond/Vollmond" nur am Tag des Ereignisses; "morgen ..." nur, wenn es morgen ist
        for name, muster in (("new_moon", _NEU[s]), ("full_moon", _VOLL[s])):
            if not re.search(muster, satz, re.IGNORECASE):
                continue
            tage = {(_zeit(x["exakt"]).date() - tag).days for x in e.get("phasen") or [] if x["phase"] == name and x.get("exakt")}
            if re.search(_HEUTE[s], satz, re.IGNORECASE) and not re.search(_NICHT_JETZT[s], satz, re.IGNORECASE) and 0 not in tage:
                out.append(f"{ASTRO}: „{kurz}“ – heute ist kein {PHASE_DE[name]} (siehe HIMMELSDATEN, Mondphasen).")
            elif re.search(_MORGEN[s], satz, re.IGNORECASE) and 1 not in tage and 0 not in tage:
                out.append(f"{ASTRO}: „{kurz}“ – morgen ist kein {PHASE_DE[name]} (siehe HIMMELSDATEN, Mondphasen).")
        # 3) Mondereignisse sind monatlich -- nie "selten"
        if re.search(_MOND_WORT[s], satz) and re.search(_SELTEN[s], satz, re.IGNORECASE):
            out.append(f"{ASTRO}: „{kurz}“ – Mondereignisse kommen jeden Monat, „{re.search(_SELTEN[s], satz, re.IGNORECASE).group(0)}“ stimmt nicht.")
    return list(dict.fromkeys(out))
