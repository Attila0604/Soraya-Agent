"""
probelauf.py -- Testlauf des Tagesplans ueber mehrere Tage, NUR ZUR ANSICHT (Auftrag Attila 09.12.2026).

Schreibt fuer die naechsten Tage die Posts einer Sprache genau wie der Tagesplan (Himmelsdaten, Themen-Idee,
Pruefungen, Lektorat), speichert aber nichts in der Datenbank und postet nichts. Ergebnis als Tabelle unter
GET /tagesplan/probe (Datum, Uhrzeit, Zeichen, Thema, Hook, Laenge der Facebook-Beschreibung, Himmelsereignisse,
verbleibende Befunde). Kosten: je Tag ein Tagesplan-Aufruf + Lektorat (wie der echte Tagesplan), ca. 0,40 $ -- darum hoechstens 2 Tage (Wunsch Attila).
"""
from __future__ import annotations

import html
import threading
import time
from datetime import date, datetime, timedelta

import db
import himmel
import posten
import tagesplan
from sprachen import planet, zeichen

STAND: dict = {"status": "leer", "zeilen": [], "fehler": None, "start": None, "tage": 0, "fertig_tage": 0}
_SPERRE = threading.Lock()
ART = {"post": "Feed-Post", "reel": "Reel", "story": "Story"}
WOCHENTAG = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]


def _ereignisse_kurz(info: dict, sprache: str) -> str:
    e = info.get("ereignisse") or {}
    teile = []
    for a in e.get("aspekte") or []:
        teile.append(f"{planet(a['a'], sprache)}–{planet(a['b'], sprache)} {a['aspect']} {str(a.get('exakt') or '')[5:16].replace('T', ' ')}")
    for p in e.get("phasen") or []:
        if str(p.get("exakt") or "")[:10] in (info["datum"], (date.fromisoformat(info["datum"]) + timedelta(days=1)).isoformat()):
            teile.append(f"{p['phase']} {p['exakt'][5:16].replace('T', ' ')} ({zeichen(p['zeichen'], sprache)})")
    for s in e.get("stationen") or []:
        if str(s.get("exakt") or "")[:10] == info["datum"]:
            teile.append(f"{planet(s['planet'], sprache)} {s['art']}")
    return "; ".join(teile) or "–"


def _zeile(p: dict, info: dict, sprache: str, zeiten: dict) -> dict:
    sk = p.get("skript") or {}
    meta = {"thema": p.get("_thema"), "reel_nr": p.get("_reel_nr"), "folien": p.get("_folien") or [],
            "bild_punkte": p.get("_bild_punkte") or []}
    post = {**{k: v for k, v in p.items() if not k.startswith("_")}, "id": 0, "sprache": sprache, "meta": meta,
            "geplant_fuer": date.fromisoformat(info["datum"])}
    try:
        fb = posten.text_fuer(post, "facebook")
    except Exception as ex:  # noqa: BLE001
        fb = f"(Fehler: {ex})"
    namen = sorted(tagesplan.zeichen_im_text(" ".join([p.get("titel") or "", sk.get("hook") or "",
                                                       (p.get("text") or "").split("\n", 1)[0]])))
    from medien import ZEICHEN_NAMEN
    spalte = {"de": 0, "en": 1, "hu": 2, "it": 3}.get(sprache, 1)
    return {"datum": info["datum"], "uhrzeit": zeiten.get(tagesplan.platz_von(post)) or "",
            "art": ("2. Reel" if p.get("_reel_nr") == 2 else ART.get(p.get("art"), p.get("art"))),
            "zeichen": ", ".join(ZEICHEN_NAMEN[i][spalte].capitalize() for i in namen) or "–",
            "thema": p.get("_thema") or "", "idee": p.get("_themen_idee") or "",
            "hook": sk.get("hook") or (p.get("text") or "").split("\n", 1)[0],
            "einblendungen": list(sk.get("einblendungen") or []), "text": p.get("text") or "",
            "fb": fb, "fb_laenge": len(fb), "himmel": _ereignisse_kurz(info, sprache),
            "befunde": list(p.get("_pruefung") or [])}


def _lauf(tage: int, sprache: str, ab: date) -> None:
    try:
        zeiten = tagesplan._posten_zeiten()
        for n in range(tage):
            tag = ab + timedelta(days=n)
            info = himmel.aufbereiten(himmel.hole_himmel(tag), tag, sprache)
            posts = tagesplan.schreibe_posts(info, sprache, db.letzte_titel(sprache), tagesplan._zielgruppe_fuer(sprache),
                                             plattformen=tagesplan.publikum_fuer(sprache))
            with _SPERRE:
                STAND["zeilen"] += [_zeile(p, info, sprache, zeiten) for p in posts]
                STAND["fertig_tage"] = n + 1
        STAND["status"] = "fertig"
    except Exception as ex:  # noqa: BLE001
        STAND.update(status="fehler", fehler=f"{type(ex).__name__}: {ex}"[:400])
        print(f"[Probelauf] FEHLER: {STAND['fehler']}", flush=True)


def starten(tage: int = 7, sprache: str = "hu", ab: date | None = None) -> dict:
    if STAND["status"] == "laeuft":
        return STAND
    ab = ab or himmel.heute() + timedelta(days=1)
    STAND.update(status="laeuft", zeilen=[], fehler=None, start=time.time(), tage=tage, fertig_tage=0, sprache=sprache,
                 ab=ab.isoformat())
    threading.Thread(target=_lauf, args=(tage, sprache, ab), daemon=True).start()
    return STAND


def seite() -> str:
    """Die Tabelle als einfache Seite (im Browser mit dem Content-Studio-Login)."""
    e = html.escape
    s = STAND
    if s["status"] == "laeuft":
        kopf = (f"<p>Läuft … {s['fertig_tage']} von {s['tage']} Tagen fertig (etwa 2–3 Minuten je Tag). "
                "Die Seite aktualisiert sich von selbst.</p><meta http-equiv='refresh' content='20'>")
    elif s["status"] == "fehler":
        kopf = f"<p class='fehler'>Fehler: {e(s['fehler'] or '')}</p>"
    elif s["status"] == "fertig":
        kopf = f"<p>Fertig: {s['tage']} Tage ab {e(str(s.get('ab')))} ({e(str(s.get('sprache')))}). Nichts wurde gespeichert oder gepostet.</p>"
    else:
        kopf = "<p>Noch kein Testlauf.</p>"
    def _knopf(tage: int, kosten: str) -> str:
        return ("<button onclick=\"fetch('/tagesplan/probe',{method:'POST',headers:{'Content-Type':'application/json'},"
                f"body:JSON.stringify({{tage:{tage},sprache:'hu'}})}}).then(()=>location.reload())\">Testlauf: {tage} "
                f"{'Tag' if tage == 1 else 'Tage'} Ungarisch (ca. {kosten})</button> ")
    knopf = "" if s["status"] == "laeuft" else _knopf(1, "0,40 $") + _knopf(2, "0,80 $")
    zeilen = []
    for z in s["zeilen"]:
        d = date.fromisoformat(z["datum"])
        ok = len(z["fb"]) <= 200
        zeilen.append(
            f"<tr><td>{WOCHENTAG[d.weekday()]} {d.strftime('%d.%m.')}</td><td>{e(z['uhrzeit'])}</td><td>{e(z['art'])}</td>"
            f"<td>{e(z['zeichen'])}</td><td>{e(z['thema'])}<br><small>{e(z['idee'])}</small></td>"
            f"<td><b>{e(z['hook'])}</b>" + "".join(f"<br>· {e(x)}" for x in z["einblendungen"])
            + f"<details><summary>Text</summary><pre>{e(z['text'])}</pre></details></td>"
            f"<td class='{'ok' if ok else 'fehler'}'>{z['fb_laenge']}<details><summary>FB</summary><pre>{e(z['fb'])}</pre></details></td>"
            f"<td><small>{e(z['himmel'])}</small></td><td><small>{'<br>'.join(e(b) for b in z['befunde']) or '✓'}</small></td></tr>")
    return ("<!doctype html><html lang='de'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width'>"
            "<title>Testlauf Tagesplan</title><style>body{font:14px/1.45 system-ui;background:#0d0d1f;color:#eee;margin:16px}"
            "table{border-collapse:collapse;width:100%}td,th{border:1px solid #333;padding:6px;vertical-align:top;text-align:left}"
            "th{background:#1b1b33;position:sticky;top:0}pre{white-space:pre-wrap;font:13px system-ui}.ok{color:#7c7}.fehler{color:#f77}"
            "button{background:#c9a86a;border:0;padding:10px 16px;border-radius:10px;font-weight:600;cursor:pointer}"
            "details summary{cursor:pointer;color:#c9a86a}</style></head><body><h1>Testlauf Tagesplan</h1>"
            f"{kopf}{knopf}<table><tr><th>Datum</th><th>Uhrzeit</th><th>Art</th><th>Zeichen</th><th>Thema / Idee</th>"
            "<th>Hook + Einblendungen</th><th>FB-Zeichen</th><th>Himmelsereignisse</th><th>Befunde</th></tr>"
            + "".join(zeilen) + "</table></body></html>")


def stand_json() -> dict:
    return {**STAND, "jetzt": datetime.now(himmel.WIEN).isoformat(timespec="seconds")}
