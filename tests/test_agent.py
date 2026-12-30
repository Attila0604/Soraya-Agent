"""Tests fuer den Soraya-Agent (Stufe 2). Echte Postgres, Claude/Backend als Attrappe."""
import base64
import json
import os
import sys
import time
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "postgresql://agent@127.0.0.1:55432/agenttest")
os.environ["AGENT_PASSWORT"] = "geheim-test"
os.environ["TAGESPLAN_AUTO"] = "0"
os.environ["REELS_WOECHENTLICH"] = ""          # die meisten Tests erwarten Reels in jeder Sprache
os.environ["ANTHROPIC_API_KEY"] = "sk-test"
sys.path.insert(0, os.environ.get("AGENT_DIR", os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import psycopg
import pytest
from fastapi.testclient import TestClient

import claude
import content_agent
import db
import himmel
import lektorat
import main
import research_agent
import tagesplan
import wirkung

AUTH = {"Authorization": "Basic " + base64.b64encode(b"soraya:geheim-test").decode()}
HEUTE = himmel.heute()
SKY = {
    "moon": {"phase": "Zunehmende Sichel", "phase_index": 1, "illumination": 12, "sign": "Sco", "sign_de": "Skorpion"},
    "sun": {"sign": "Lib", "sign_de": "Waage"},
    "retrograde": [{"planet": "Venus", "key": "Venus", "until": (HEUTE + timedelta(days=30)).isoformat()}],
    "retrograde_soon": [{"planet": "Merkur", "key": "Mercury", "from": (HEUTE + timedelta(days=5)).isoformat()}],
    "next_new_moon": (HEUTE + timedelta(days=27)).isoformat() + "T07:02+00:00",
    "next_full_moon": (HEUTE + timedelta(days=2)).isoformat() + "T04:11+00:00",
}


FEED_TEXT = ("Spürst du heute alles ein bisschen lauter? Der Mond wandert durch den Skorpion und macht kleine Dinge "
             "groß. Ein Satz in der Gruppe, eine Nachricht ohne Antwort – alles trifft tiefer als sonst. Das ist kein "
             "Drama, das ist Ehrlichkeit. Nutze den Tag für ein Gespräch, das du schon lange führen willst. Sag es "
             "ruhig, aber sag es. Speichere dir den Post für den Vollmond in zwei Tagen.\n\n"
             "Welches Zeichen bist du? Schreib dein Emoji in die Kommentare 👇")
TAGS = ["#astrologie", "#mondphase", "#horoskop", "#skorpion", "#soraya"]
EN_TEXT = ("Feeling everything a little louder today? The Moon moves through Scorpio and turns small moments into big "
           "ones. A message left on read, one sentence in the group chat – it all lands deeper. That is not drama, it "
           "is honesty. Use the day for the conversation you have been putting off. Say it softly, but say it. Save "
           "this post for the Full Moon in two days.\n\nWhich sign are you? Drop your emoji below 👇")


def tagesplan_antwort(sprache="de"):
    a = _tagesplan_antwort(sprache)
    for p in a["posts"]:          # Content Studio v2: FB-Beschreibung und Musik-Tipp (Story leer)
        p.setdefault("fb_beschreibung", "" if p["art"] == "story" else "Skorpion, heute trifft alles tiefer. #soraya #astrologie #horoskop")
        p.setdefault("musik_tipp", "" if p["art"] == "story" else "calm piano")
    return a


def _tagesplan_antwort(sprache="de"):
    return {"thema": "Vollmond naht", "posts": [
        {"art": "post", "platform": "instagram", "titel": f"Vollmond {sprache}", "untertitel": "U",
         "text": EN_TEXT if sprache == "en" else FEED_TEXT,
         "hashtags": TAGS, "bild_punkte": ["Skorpion: ehrlich sein", "Stier: langsam", "Krebs: Bauchgefühl"],
         "skript": {"hook": "", "szenen": [], "einblendungen": [], "schluss": ""}},
        {"art": "reel", "platform": "tiktok", "titel": "Reel", "untertitel": "U", "text": "Two nights to go. Can you feel it?" if sprache == "en" else "Caption mit Hook. Zwei Nächte noch. Spürst du es?",
         "hashtags": TAGS[:4], "bild_punkte": [],
         "skript": {"hook": "Scorpio, Hook!", "szenen": ["S1", "S2", "S3"], "einblendungen": ["Eins zwei", "Drei vier", "Fünf"],
                    "schluss": "Link in Bio"}},
        {"art": "story", "platform": "instagram", "titel": "Story", "untertitel": "U", "text": "How do you sleep? Reply with 🌙" if sprache == "en" else "Wie schläfst du? Antworte mit 🌙",
         "hashtags": ["#mondphase"], "bild_punkte": [], "skript": {"hook": "", "szenen": [], "einblendungen": [], "schluss": ""}},
    ]}


_REEL2_ECHT = tagesplan.reel2_format


@pytest.fixture(autouse=True)
def frische_db(monkeypatch):
    # das 2. Reel wechselt je Wochentag das Format -- die Test-Antworten sind Drei-Zeichen-Checks (sonst haengt es am Datum)
    monkeypatch.setattr(tagesplan, "reel2_format", lambda tag: "dreier")
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute("drop table if exists soraya_kommentare, soraya_pins, soraya_veroeffentlichungen, soraya_medien, soraya_posts, soraya_zielgruppen, soraya_tagesplaene, soraya_einstellungen cascade;")
    db.init_db()
    aufrufe = []

    def fake_frage(system, frage, schema, **kw):
        aufrufe.append({"system": system, "frage": frage, "schema": schema, **kw})
        if "posts" in schema["properties"] and "thema" in schema["properties"]:
            return tagesplan_antwort("en" if "English" in frage else "de")
        if "posts" in schema["properties"]:
            return {"posts": [{"platform": "instagram", "titel": "T", "untertitel": "U", "text": "Hallo",
                               "hashtags": ["#x", "#y"]}] * 5}
        return {"bereich": "B", "wer_sind_sie": "W", "beschaeftigt_sie": ["a"], "wuensche": [], "sprache": [],
                "content_ideen": [], "worauf_achten": [], "luecke_am_markt": [], "unsicher": [], "antwort_auf_frage": ""}
    for modul in (tagesplan, content_agent, research_agent):
        monkeypatch.setattr(modul, "frage_json", fake_frage)
    monkeypatch.setattr(lektorat, "frage_json", lambda *a, **k: {"korrekturen": []})
    monkeypatch.setattr(himmel, "hole_himmel", lambda tag=None: SKY)
    yield aufrufe


client = TestClient(main.app)
ECHT_HOLE_HIMMEL = himmel.hole_himmel


# ---------------------------------------------------------------- Grundlagen
def test_alte_tabelle_wird_erweitert():
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute("drop table soraya_posts cascade;")
        conn.execute("create table soraya_posts (id bigint generated always as identity primary key, platform text not null,"
                     " text text not null, hashtags text, status text not null default 'entwurf',"
                     " created_at timestamptz not null default now());")
        conn.execute("insert into soraya_posts (platform, text, hashtags) values ('instagram', 'alt', '#alt');")
    db.init_db()
    db.init_db()  # zweimal: darf nichts kaputt machen
    alt = db.lade_posts()[0]
    assert alt["text"] == "alt" and alt["sprache"] == "de" and alt["quelle"] == "studio" and alt["art"] == "post"


def test_anmeldung_noetig():
    assert client.get("/health").status_code == 200
    for methode, pfad in (("get", "/tagesplan"), ("post", "/tagesplan"), ("get", "/wirkung"),
                          ("patch", "/content/1"), ("delete", "/content/1"), ("get", "/himmel")):
        assert getattr(client, methode)(pfad).status_code == 401, pfad


# ---------------------------------------------------------------- Content Studio
def test_content_in_sprache(frische_db):
    r = client.post("/content", json={"thema": "Vollmond", "anzahl": 2, "sprache": "hu"}, headers=AUTH)
    assert r.status_code == 200, r.text
    posts = r.json()["posts"]
    assert len(posts) == 2 and all(p["sprache"] == "hu" and p["quelle"] == "studio" and p["titel"] == "T" for p in posts)
    assert posts[0]["hashtags"] == "#x #y"
    assert "magyar" in frische_db[-1]["frage"]


def test_content_filter_und_plan():
    a, b, c = db.speichere_posts([{"text": "a", "sprache": "de"}, {"text": "b", "sprache": "en"}, {"text": "c"}])
    db.aendere_post(a["id"], {"geplant_fuer": HEUTE})
    db.aendere_post(b["id"], {"geplant_fuer": HEUTE + timedelta(days=30)})
    r = client.get(f"/content?von={HEUTE}&bis={HEUTE + timedelta(days=6)}", headers=AUTH).json()["posts"]
    assert {p["text"] for p in r} == {"a", "c"}  # c ohne Datum gehoert zum Einplanen dazu
    r = client.get("/content?sprache=en", headers=AUTH).json()["posts"]
    assert [p["text"] for p in r] == ["b"]
    db.speichere_posts([{"text": f"h{i}"} for i in range(5)], quelle="himmel", geplant_fuer=HEUTE)
    r = client.get("/content?himmel=false&limit=2", headers=AUTH).json()["posts"]
    assert [p["text"] for p in r] == ["c", "b"]  # nur eigene, neueste zuerst
    assert len(client.get("/content?himmel=true", headers=AUTH).json()["posts"]) == 5


def test_post_bearbeiten_status_loeschen():
    (p,) = db.speichere_posts([{"text": "x"}])
    url = f"/content/{p['id']}"
    r = client.patch(url, json={"status": "gepostet", "text": "neu", "geplant_fuer": str(HEUTE)}, headers=AUTH).json()["post"]
    assert r["status"] == "gepostet" and r["gepostet_am"] and r["text"] == "neu" and r["geplant_fuer"] == str(HEUTE)
    r = client.patch(url, json={"status": "freigegeben", "geplant_fuer": None}, headers=AUTH).json()["post"]
    assert r["gepostet_am"] is None and r["geplant_fuer"] is None
    assert client.patch(url, json={"status": "quatsch"}, headers=AUTH).status_code == 400
    assert client.patch(url, json={}, headers=AUTH).status_code == 400
    assert client.patch("/content/999999", json={"text": "x"}, headers=AUTH).status_code == 404
    assert client.delete(url, headers=AUTH).status_code == 200
    assert client.delete(url, headers=AUTH).status_code == 404


# ---------------------------------------------------------------- Himmel
def test_himmel_aufbereitet():
    info = himmel.aufbereiten(SKY, HEUTE, "hu")
    assert info["mond_zeichen"] == "Skorpió" and info["mond_phase"] == "Növő holdsarló"
    assert info["vollmond"]["in_tagen"] == 2 and info["neumond"]["in_tagen"] == 27
    assert info["ruecklaeufig"][0]["planet"] == "Vénusz" and info["bald_ruecklaeufig"][0]["planet"] == "Merkúr"
    text = himmel.als_text(info)
    assert "in 2 Tagen" in text and "Skorpió" in text
    r = client.get("/himmel?sprache=it", headers=AUTH).json()
    assert r["mond_zeichen"] == "Scorpione"


# ---------------------------------------------------------------- Tagesplan
def test_tagesplan_einmal_pro_tag_und_sprache(frische_db):
    r = tagesplan.erstelle("de")
    assert r["status"] == "fertig" and r["posts"] == 3
    posts = db.lade_posts(von=HEUTE, bis=HEUTE)
    assert {p["art"] for p in posts} == {"post", "reel", "story"}
    reel = next(p for p in posts if p["art"] == "reel")
    assert reel["skript"]["hook"] == "Scorpio, Hook!" and reel["meta"]["phase_index"] == 1
    assert next(p for p in posts if p["art"] == "post")["skript"] is None
    assert all(p["quelle"] == "himmel" and p["geplant_fuer"] == HEUTE for p in posts)
    n = len(frische_db)
    assert tagesplan.erstelle("de")["status"] == "schon_da" and len(frische_db) == n  # kein zweiter Claude-Aufruf
    assert "Skorpion" in frische_db[0]["frage"] and "Link in Bio" in frische_db[0]["system"]


def test_tagesplan_kennt_letzte_titel(frische_db):
    db.speichere_posts([{"text": "x", "titel": "Gestern schon da", "sprache": "en"}], quelle="himmel",
                       geplant_fuer=HEUTE - timedelta(days=1))
    tagesplan.erstelle("en")
    assert "Gestern schon da" in frische_db[-1]["frage"] and "English" in frische_db[-1]["frage"]


def test_tagesplan_neu_behaelt_bearbeitete():
    tagesplan.erstelle("de")
    posts = db.lade_posts(von=HEUTE, bis=HEUTE)
    time.sleep(0.01)
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:  # bearbeiteter Entwurf (spaeter geaendert)
        conn.execute("update soraya_posts set text = 'von Hand', aktualisiert = now() + interval '1 minute' where id = %s",
                     (posts[0]["id"],))
    # schon gepostet -> bleibt, und fuer diesen Platz kommt kein zweiter Entwurf
    zid = db.plane_veroeffentlichung(posts[1]["id"], "facebook", datetime.now(himmel.WIEN), zurueckgeben=True)
    db.setze_veroeffentlichung(zid, "fertig", extern_id="x")
    assert tagesplan.erstelle("de", erzwingen=True)["status"] == "fertig"
    neu = db.lade_posts(von=HEUTE, bis=HEUTE)
    texte = [p["text"] for p in neu]
    # „Alle neu erstellen“ ersetzt auch bearbeitete Entwuerfe (Wunsch 09.11.: sonst zwei 2. Reels, das alte ging raus)
    assert "von Hand" not in texte and len(neu) == len(posts)
    assert posts[1]["id"] in [p["id"] for p in neu]


def test_tagesplan_fehler_und_wiederholung(monkeypatch):
    def kaputt(*a, **k):
        raise RuntimeError("Claude weg")
    monkeypatch.setattr(tagesplan, "frage_json", kaputt)
    r = tagesplan.erstelle("it")
    assert r["status"] == "fehler" and "Claude weg" in r["fehler"]
    assert tagesplan.erstelle("it")["status"] == "schon_da"  # nicht sofort erneut (Kosten)
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute("update soraya_tagesplaene set aktualisiert = now() - interval '31 minutes'")
    monkeypatch.setattr(tagesplan, "frage_json", lambda *a, **k: tagesplan_antwort("it"))
    assert tagesplan.erstelle("it")["status"] == "fertig"
    lauf = db.lade_tagesplaene(HEUTE)[0]
    assert lauf["versuche"] == 2 and lauf["himmel"]["mond_zeichen"] == "Scorpione"


def test_tagesplan_hoechstens_drei_versuche(monkeypatch):
    monkeypatch.setattr(tagesplan, "frage_json", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("weg")))
    for _ in range(5):
        tagesplan.erstelle("de")
        with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
            conn.execute("update soraya_tagesplaene set aktualisiert = now() - interval '31 minutes'")
    assert db.lade_tagesplaene(HEUTE)[0]["versuche"] == 3


def test_tagesplan_knopf_wiederholt_fehler_sofort(monkeypatch):
    monkeypatch.setattr(tagesplan, "frage_json", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("Schlüssel ungültig")))
    assert tagesplan.erstelle("de")["status"] == "fehler"
    assert tagesplan.erstelle("de")["status"] == "schon_da"            # Zeitplan wartet
    monkeypatch.setattr(tagesplan, "frage_json", lambda *a, **k: tagesplan_antwort())
    assert tagesplan.erstelle("de", manuell=True)["status"] == "fertig"  # Knopf: sofort
    assert tagesplan.erstelle("de", manuell=True)["status"] == "schon_da"  # fertige nicht nochmal


def test_himmel_fuer_anderen_tag(monkeypatch):
    gesehen = []
    def fake_get(url, params=None, timeout=None):
        gesehen.append(params)
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"ok": True, "data": SKY})
    monkeypatch.setattr(himmel, "hole_himmel", himmel.hole_himmel.__wrapped__ if hasattr(himmel.hole_himmel, "__wrapped__") else ECHT_HOLE_HIMMEL)
    monkeypatch.setattr(himmel.requests, "get", fake_get)
    himmel.hole_himmel(); himmel.hole_himmel(HEUTE); himmel.hole_himmel(HEUTE + timedelta(days=3))
    assert gesehen == [None, None, {"datum": (HEUTE + timedelta(days=3)).isoformat()}]


def test_vorplanen(frische_db, monkeypatch):
    tage_gefragt = []
    monkeypatch.setattr(himmel, "hole_himmel", lambda tag=None: tage_gefragt.append(tag) or SKY)
    r = client.post("/tagesplan/vorplanen", json={"tage": 3, "sprachen": ["en", "de"]}, headers=AUTH).json()
    morgen = HEUTE + timedelta(days=1)
    assert r["gestartet"] and r["von"] == morgen.isoformat() and r["sprachen"] == ["de", "en"]
    for _ in range(80):
        stand = client.get(f"/tagesplan/zeitraum?von={morgen}&bis={HEUTE + timedelta(days=3)}", headers=AUTH).json()
        if len([l for l in stand["laeufe"] if l["status"] == "fertig"]) == 6:
            break
        time.sleep(0.1)
    assert len([l for l in stand["laeufe"] if l["status"] == "fertig"]) == 6
    assert sorted(set(tage_gefragt)) == [morgen, morgen + timedelta(days=1), morgen + timedelta(days=2)]
    assert len(db.lade_posts(von=morgen, bis=morgen + timedelta(days=2))) == 18
    assert not db.lade_posts(von=HEUTE, bis=HEUTE)  # heute bleibt unberuehrt
    # zweimal: alles schon da -> keine weiteren Claude-Aufrufe
    n = len(frische_db)
    client.post("/tagesplan/vorplanen", json={"tage": 3, "sprachen": ["de", "en"]}, headers=AUTH)
    time.sleep(0.5)
    assert len(frische_db) == n
    assert client.get(f"/tagesplan/zeitraum?von={HEUTE}&bis={HEUTE + timedelta(days=90)}", headers=AUTH).status_code == 400


def test_vorplanen_nur_einmal_gleichzeitig():
    assert tagesplan._vorplanen_sperre.acquire(blocking=False)
    try:
        assert tagesplan.vorplanen(2, ["de"]) == {"gestartet": False, "grund": "Vorplanen läuft bereits."}
    finally:
        tagesplan._vorplanen_sperre.release()


def test_links(monkeypatch):
    r = client.get("/links", headers=AUTH).json()
    assert r["post_muster"] == "https://www.sorayaluxuryastroguide.com/?q=p{id}"
    assert r["bio"]["instagram"].endswith("?q=bio-ig") and set(r["bio"]) == {"instagram", "tiktok", "facebook", "linkedin"}
    monkeypatch.setenv("LINK_BASIS", "https://beispiel.at")
    assert client.get("/links", headers=AUTH).json()["bio"]["tiktok"] == "https://beispiel.at/?q=bio-tt"
    assert client.get("/links").status_code == 401


def test_zeitplan(monkeypatch, frische_db):
    import themen
    monkeypatch.setattr(themen, "befunde", lambda p, frueher: [])   # gleiche Testtexte an beiden Tagen -- hier nicht das Thema
    monkeypatch.setenv("TAGESPLAN_AUTO", "0")
    assert tagesplan.pruefe_faellige(jetzt_stunde=12) == []
    monkeypatch.setenv("TAGESPLAN_AUTO", "1")
    assert tagesplan.pruefe_faellige(jetzt_stunde=12) == []      # Schalter steht standardmaessig auf aus
    tagesplan.automatik_setzen(True)
    monkeypatch.setenv("TAGESPLAN_SPRACHEN", "it, de ,xx")
    monkeypatch.setenv("TAGESPLAN_STUNDE", "7")
    assert tagesplan.pruefe_faellige(jetzt_stunde=6) == []
    r = tagesplan.pruefe_faellige(jetzt_stunde=7)
    # heute und schon morgen (Zeit zum Pruefen)
    assert [x["sprache"] for x in r] == ["de", "it", "de", "it"] and all(x["status"] == "fertig" for x in r)
    assert all(x["status"] == "schon_da" for x in tagesplan.pruefe_faellige(jetzt_stunde=9))
    # DE: je 1 Aufruf; IT: Testtext ist deutsch -> Qualitaetspruefung -> je 1 Korrekturdurchgang
    # und danach je 2 gezielte Nachbesserungen des einen Eintrags (die Attrappe liefert nie etwas Besseres)
    assert len(frische_db) == 10 and sum("Probleme" in a["frage"] for a in frische_db) == 6
    assert sum("Überarbeite jetzt NUR" in a["frage"] for a in frische_db) == 4
    assert len(db.lade_posts_zeitraum(HEUTE + timedelta(days=1), HEUTE + timedelta(days=1))) == 6


def test_automatik_schalter(monkeypatch, frische_db):
    monkeypatch.delenv("TAGESPLAN_AUTO", raising=False)
    d = client.get("/tagesplan", headers=AUTH).json()
    assert d["automatisch"] is False and d["automatik_gesperrt"] is False
    assert client.put("/tagesplan/automatik", json={"an": True}, headers=AUTH).json() == {"automatisch": True}
    assert client.get("/tagesplan", headers=AUTH).json()["automatisch"] is True
    assert [x["status"] for x in tagesplan.pruefe_faellige(jetzt_stunde=12)] == ["fertig"] * 8
    assert client.put("/tagesplan/automatik", json={"an": False}, headers=AUTH).json() == {"automatisch": False}
    n = len(frische_db)
    assert tagesplan.pruefe_faellige(jetzt_stunde=12) == [] and len(frische_db) == n
    # Railway-Sperre schlaegt den Schalter
    monkeypatch.setenv("TAGESPLAN_AUTO", "0")
    r = client.put("/tagesplan/automatik", json={"an": True}, headers=AUTH)
    assert r.status_code == 409 and "TAGESPLAN_AUTO" in r.json()["detail"]
    assert client.get("/tagesplan", headers=AUTH).json()["automatik_gesperrt"] is True
    # Datenbankfehler -> lieber aus
    monkeypatch.delenv("TAGESPLAN_AUTO")
    monkeypatch.setattr(db, "lade_einstellung", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("weg")))
    assert tagesplan.automatisch() is False


def test_tagesplan_knopf_im_hintergrund():
    r = client.post("/tagesplan", json={"sprachen": ["hu", "en"]}, headers=AUTH).json()
    assert r["gestartet"] == ["en", "hu"]
    for _ in range(50):
        stand = client.get("/tagesplan", headers=AUTH).json()
        if len([l for l in stand["laeufe"] if l["status"] == "fertig"]) == 2:
            break
        time.sleep(0.1)
    assert {l["sprache"] for l in stand["laeufe"] if l["status"] == "fertig"} == {"en", "hu"}
    assert len(stand["posts"]) == 6 and stand["sprachen"] == ["de", "en", "hu", "it"]


# ---------------------------------------------------------------- Wirkung
def test_wirkung(monkeypatch):
    monkeypatch.delenv("AGENT_STATS_TOKEN", raising=False)
    r = client.get("/wirkung", headers=AUTH).json()
    assert r["eingerichtet"] is False and "AGENT_STATS_TOKEN" in r["hinweis"]
    monkeypatch.setenv("AGENT_STATS_TOKEN", "z" * 32)
    gesehen = {}

    def fake_get(url, params=None, headers=None, timeout=None):
        gesehen.update(url=url, params=params, headers=headers)
        return SimpleNamespace(status_code=200, json=lambda: {"ok": True, "data": {"tage": [{"datum": "x"}]}}, text="")
    monkeypatch.setattr(wirkung.requests, "get", fake_get)
    r = client.get("/wirkung?tage=14", headers=AUTH).json()
    assert r["eingerichtet"] and r["statistik"]["tage"][0]["datum"] == "x"
    assert gesehen["url"].endswith("/internal/statistik") and gesehen["headers"]["X-Agent-Token"] == "z" * 32
    assert gesehen["params"] == {"tage": 14}
    monkeypatch.setattr(wirkung.requests, "get", lambda *a, **k: SimpleNamespace(status_code=401, json=dict, text=""))
    r = client.get("/wirkung", headers=AUTH).json()
    assert r["eingerichtet"] is False and "passt nicht" in r["hinweis"]


# ---------------------------------------------------------------- Zielgruppe
def test_zielgruppe_ohne_frage(monkeypatch):
    monkeypatch.setattr(main, "quelle_websuche", lambda begriffe, land: "Fundstueck")
    r = client.post("/zielgruppe", json={"bereich": "mond", "quellen": ["websuche"]}, headers=AUTH)
    assert r.status_code == 200, r.text
    assert "antwort_auf_frage" not in r.json()["profil"]


def _profil(bereich, wer, worte):
    return {"wer_sind_sie": wer, "beschaeftigt_sie": ["Trennung", "Neuanfang", "Selbstwert", "Familie", "Geld"],
            "sprache": worte, "wuensche": ["Klarheit"], "worauf_achten": ["keine Angst machen"], "content_ideen": ["X"]}


def test_zielgruppe_speichert_land_und_markierung(monkeypatch):
    monkeypatch.setattr(main, "quelle_websuche", lambda begriffe, land: "Fundstueck")
    r = client.post("/zielgruppe", json={"bereich": "mond", "land": "hu", "quellen": ["websuche"]}, headers=AUTH)
    zid = r.json()["id"]
    d = client.get("/zielgruppen", headers=AUTH).json()
    z = d["zielgruppen"][0]
    assert z["land"] == "hu" and z["im_tagesplan"] is False
    # nichts markiert -> das ungarische Profil gilt automatisch nur fuer Ungarisch (nicht fuer fremde Sprachen)
    assert d["im_tagesplan"]["hu"]["id"] == zid and d["im_tagesplan"]["hu"]["automatisch"] is True
    assert "de" not in d["im_tagesplan"]
    r = client.patch(f"/zielgruppen/{zid}", json={"im_tagesplan": True}, headers=AUTH)
    assert r.status_code == 200 and r.json()["zielgruppe"]["im_tagesplan"] is True
    assert client.get("/zielgruppen", headers=AUTH).json()["im_tagesplan"]["hu"]["automatisch"] is False
    assert client.patch("/zielgruppen/999999", json={"im_tagesplan": True}, headers=AUTH).status_code == 404
    assert client.patch(f"/zielgruppen/{zid}", json={}, headers=AUTH).status_code == 422


def test_zielgruppe_je_sprache_nach_land():
    alt = db.speichere_zielgruppe("Allgemein", _profil("A", "Alle", []))
    hu = db.speichere_zielgruppe("Szerelem", _profil("H", "Ungarische Frauen 25-40", []), land="hu")
    at = db.speichere_zielgruppe("Liebe", _profil("L", "Frauen in Wien", []), land="at")
    neu = db.speichere_zielgruppe("Neueste", _profil("N", "N", []), land="us")
    w = tagesplan.zielgruppen_je_sprache()
    # nichts markiert: je Sprache passendes Land, sonst ohne Land, sonst das neueste
    assert {s: x["id"] for s, x in w.items()} == {"de": at["id"], "en": neu["id"], "hu": hu["id"], "it": alt["id"]}
    assert all(x["automatisch"] for x in w.values())
    for z in (hu, at, alt):
        db.setze_zielgruppe_im_tagesplan(z["id"], True)
    w = tagesplan.zielgruppen_je_sprache()
    # passendes Land zuerst, sonst das neueste markierte (at); unmarkiertes "Neueste" nie
    assert w["hu"]["id"] == hu["id"] and w["de"]["id"] == at["id"]
    assert w["en"]["id"] == at["id"] and w["it"]["id"] == at["id"]
    assert not any(x["automatisch"] for x in w.values())


def test_tagesplan_schreibt_fuer_zielgruppe(frische_db):
    z = db.speichere_zielgruppe("Liebe & Beziehung", _profil("L", "Frauen 28-45 nach einer Trennung",
                                ["Bauchgefühl", "toxisch", "loslassen", "Energie", "Seelenverwandter", "Zeichen", "zu viel"]), land="at")
    db.setze_zielgruppe_im_tagesplan(z["id"], True)
    assert tagesplan.erstelle("de")["status"] == "fertig"
    frage = frische_db[-1]["frage"]
    assert "Zielgruppe (Recherche „Liebe & Beziehung“)" in frage and "Frauen 28-45 nach einer Trennung" in frage
    assert "Trennung; Neuanfang; Selbstwert; Familie" in frage and "Familie; Geld" not in frage   # hoechstens 4
    assert "Seelenverwandter; Zeichen" in frage and "zu viel" not in frage               # hoechstens 6
    assert "nicht wörtlich zitieren" in frische_db[-1]["system"]
    posts = db.lade_posts(von=HEUTE, bis=HEUTE)
    assert all(p["meta"]["zielgruppe"] == "Liebe & Beziehung" and p["meta"]["phase_index"] == 1 for p in posts)


def test_tagesplan_ohne_zielgruppe_wie_bisher(frische_db, monkeypatch):
    assert tagesplan.erstelle("de")["status"] == "fertig"
    assert "Zielgruppe" not in frische_db[-1]["frage"]
    assert all("zielgruppe" not in p["meta"] for p in db.lade_posts(von=HEUTE, bis=HEUTE))
    # Datenbankfehler beim Profil stoppt den Tagesplan nicht
    monkeypatch.setattr(db, "lade_zielgruppen", lambda limit=50: (_ for _ in ()).throw(RuntimeError("weg")))
    assert tagesplan.erstelle("en")["status"] == "fertig"


# ---------------------------------------------------------------- Bilder, Reels, Wochenpaket
import io as _io
import zipfile as _zip
import paket
import reel
from PIL import Image as _Image


def _warte(fn, bis, sekunden=120):
    ende = time.time() + sekunden
    while time.time() < ende:
        r = fn()
        if bis(r):
            return r
        time.sleep(0.3)
    raise AssertionError(f"Zeitueberschreitung: {r}")


def test_bild_vom_server_mit_zwischenspeicher(monkeypatch):
    tagesplan.erstelle("hu")
    posts = db.lade_posts(von=HEUTE, bis=HEUTE)
    post = next(p for p in posts if p["art"] == "post")
    r = client.get(f"/medien/{post['id']}/bild", headers=AUTH)
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    assert _Image.open(_io.BytesIO(r.content)).size == (1080, 1350)            # Feed-Post: Feed-Format
    klein = client.get(f"/medien/{post['id']}/bild?klein=true", headers=AUTH)
    assert _Image.open(_io.BytesIO(klein.content)).size == (300, 375) and len(klein.content) < len(r.content)
    story = client.get(f"/medien/{post['id']}/bild?format=story&download=true", headers=AUTH)
    assert _Image.open(_io.BytesIO(story.content)).size == (1080, 1920)
    assert story.headers["content-disposition"].endswith('-post-hu-story.jpg"')
    # zweiter Aufruf kommt aus dem Zwischenspeicher, nach einer Aenderung wird neu gezeichnet
    gezeichnet = []
    echt = paket.medien.bild
    monkeypatch.setattr(paket.medien, "bild", lambda *a, **k: gezeichnet.append(1) or echt(*a, **k))
    assert client.get(f"/medien/{post['id']}/bild", headers=AUTH).content == r.content and not gezeichnet
    client.patch(f"/content/{post['id']}", json={"titel": "Neu"}, headers=AUTH)
    assert client.get(f"/medien/{post['id']}/bild", headers=AUTH).content != r.content and gezeichnet
    assert client.get("/medien/999999/bild", headers=AUTH).status_code == 404
    # geloeschter Post nimmt seine Bilder mit
    client.delete(f"/content/{post['id']}", headers=AUTH)
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        assert c.execute("select count(*) from soraya_medien where post_id = %s", (post["id"],)).fetchone()[0] == 0


def test_reel_video(frische_db):
    tagesplan.erstelle("de")
    posts = db.lade_posts(von=HEUTE, bis=HEUTE)
    r_ = next(p for p in posts if p["art"] == "reel")
    assert client.post(f"/medien/{posts[0]['id'] if posts[0]['art'] != 'reel' else posts[1]['id']}/video",
                       headers=AUTH).status_code == 400
    assert client.get(f"/medien/{r_['id']}/video", headers=AUTH).status_code == 404
    st = client.post(f"/medien/{r_['id']}/video", headers=AUTH).json()
    assert st["status"] == "laeuft"
    st = _warte(lambda: client.get(f"/medien/{r_['id']}/video/stand", headers=AUTH).json(), lambda x: x["status"] != "laeuft")
    assert st["status"] == "fertig", st
    v = client.get(f"/medien/{r_['id']}/video?download=true", headers=AUTH)
    assert v.status_code == 200 and v.headers["content-type"] == "video/mp4" and v.content[4:8] == b"ftyp"
    assert v.headers["content-disposition"].endswith('-reel-de.mp4"') and len(v.content) > 100_000
    assert client.post(f"/medien/{r_['id']}/video", headers=AUTH).json()["status"] == "fertig"   # Zwischenspeicher


def test_reel_texte_und_zeitplan():
    p = {"skript": {"hook": "Hook", "einblendungen": ["Eins", "Zwei", "Hook"], "schluss": "Ende"}, "titel": "T"}
    assert reel.texte(p) == (["Hook", "Eins", "Zwei"], "Ende")
    alt = {"skript": {"hook": "Nur Hook", "szenen": ["Kamera schwenkt"]}, "titel": "Titel", "untertitel": "Unter"}
    assert reel.texte(alt)[0] == ["Nur Hook", "Titel", "Unter"]          # Regieanweisungen nie ins Bild
    plan, end_start, dauer = reel.zeitplan(["a b c", "d e f g h i j k", "x"])
    assert all(b > a for a, b in plan) and plan[-1][1] < end_start < dauer and 10 < dauer < 25


def test_tagesplan_fragt_einblendungen(frische_db):
    tagesplan.erstelle("de")
    assert "einblendungen" in frische_db[-1]["schema"]["properties"]["posts"]["items"]["properties"]["skript"]["required"]
    assert "Text-Video" in frische_db[-1]["system"] and "einblendungen" in frische_db[-1]["system"]


def test_wochenpaket(monkeypatch):
    monkeypatch.setattr(reel, "als_bytes", lambda post, tiktok=False: b"\x00\x00\x00\x18ftypmp42-fake-video")
    for s in ("de", "hu"):
        tagesplan.erstelle(s)
    morgen = HEUTE + timedelta(days=1)
    tagesplan.erstelle("de", tag=morgen)
    alle = db.lade_posts_zeitraum(HEUTE, morgen)
    assert len(alle) == 9
    for p in alle:
        if p["sprache"] == "de" and p["geplant_fuer"] == HEUTE:
            db.aendere_post(p["id"], {"status": "freigegeben"})
    # nur freigegebene: nichts auf Ungarisch
    leer = client.post("/wochenpaket", json={"von": HEUTE.isoformat(), "sprachen": ["hu"]}, headers=AUTH).json()
    assert leer["status"] == "leer"
    st = client.post("/wochenpaket", json={"von": HEUTE.isoformat(), "tage": 2, "sprachen": ["de", "hu"]}, headers=AUTH).json()
    st = _warte(lambda: client.get(f"/wochenpaket/{st['id']}", headers=AUTH).json(), lambda x: x["status"] != "laeuft")
    assert st["status"] == "fertig" and st["gesamt"] == 3 and st["fertig"] == 3, st
    z = client.get(f"/wochenpaket/{st['id']}/datei", headers=AUTH)
    assert z.headers["content-type"] == "application/zip"
    namen = _zip.ZipFile(_io.BytesIO(z.content)).namelist()
    tag = f"{HEUTE.isoformat()}_"
    assert any(n.endswith("/LIES-MICH.txt") for n in namen) and any(n.endswith("/uebersicht.csv") for n in namen)
    assert any(tag in n and n.endswith("DE_1_Feed-Post.jpg") for n in namen)
    assert any(tag in n and n.endswith("DE_2_Reel.mp4") for n in namen)
    assert any(tag in n and n.endswith("DE_3_Story.jpg") for n in namen) and not any("HU_" in n for n in namen)
    zf = _zip.ZipFile(_io.BytesIO(z.content))
    txt = zf.read(next(n for n in namen if n.endswith("DE_1_Feed-Post.txt"))).decode()
    assert "Text zum Kopieren" in txt and "#astrologie #mondphase" in txt and "?q=p" in txt
    csvtext = zf.read(next(n for n in namen if n.endswith("uebersicht.csv"))).decode("utf-8-sig")
    assert csvtext.count("\n") == 4 and "Feed-Post" in csvtext
    # alle Posts, ohne Videos: Reels als Bild
    st = client.post("/wochenpaket", json={"von": HEUTE.isoformat(), "tage": 2, "nur_freigegebene": False,
                                           "mit_videos": False}, headers=AUTH).json()
    st = _warte(lambda: client.get(f"/wochenpaket/{st['id']}", headers=AUTH).json(), lambda x: x["status"] != "laeuft")
    namen = _zip.ZipFile(_io.BytesIO(client.get(f"/wochenpaket/{st['id']}/datei", headers=AUTH).content)).namelist()
    assert st["gesamt"] == 9 and not any(n.endswith(".mp4") for n in namen) and any(n.endswith("DE_2_Reel.jpg") for n in namen)
    assert client.get("/wochenpaket/gibtsnicht", headers=AUTH).status_code == 404


# ---------------------------------------------------------------- Automatisch posten (Meta simuliert)
from datetime import datetime as _dt, time as _time
from urllib.parse import parse_qs as _pq, urlparse as _up
import meta
import posten


class FakeMeta:
    """Simuliert Graph API, Instagram-API und rupload; merkt sich alle Aufrufe."""
    def __init__(self, fehler_bei=None):
        self.aufrufe = []
        self.fehler_bei = fehler_bei
        self.n = 0
        self.follower = 250
        self.ig_insights_fehler = False

    def _r(self, daten, code=200):
        return SimpleNamespace(status_code=code, json=lambda: daten, text=json.dumps(daten))

    def get(self, url, params=None, timeout=None):
        self.aufrufe.append(("GET", url, dict(params or {})))
        if url.endswith("/oauth/access_token"):
            return self._r({"access_token": "LANG" if (params or {}).get("grant_type") == "fb_exchange_token" else "KURZ"})
        if url.endswith("/me/accounts"):
            return self._r({"data": [{"id": "111", "name": "Andere Seite", "access_token": "X"},
                                     {"id": "123", "name": "Soraya Luxury Astrology", "access_token": "SEITE"}]})
        if url == "https://graph.instagram.com/access_token":
            return self._r({"access_token": "IGLANG", "expires_in": 5184000})
        if url == "https://graph.instagram.com/refresh_access_token":
            return self._r({"access_token": "IGNEU", "expires_in": 5184000})
        if url.endswith("/me"):
            if "followers_count" in (params or {}).get("fields", ""):
                return self._r({"username": "soraya.astro", "followers_count": self.follower, "media_count": 12})
            return self._r({"user_id": "1789", "username": "soraya.astro"})
        if url.endswith("/insights") and "graph.instagram.com" in url:
            if self.ig_insights_fehler == "weg":
                return self._r({"error": {"message": "Unsupported get request. Object with ID '1812' does not exist, cannot be "
                                          "loaded due to missing permissions, or does not support this operation",
                                          "code": 100}}, 400)
            if self.ig_insights_fehler == "wenig":
                return self._r({"error": {"message": "(#10) Not enough viewers for the media to show insights",
                                          "code": 10}}, 400)
            if self.ig_insights_fehler:
                return self._r({"error": {"message": "(#10) Application does not have permission for this action",
                                          "code": 10}}, 400)
            if "views" in params["metric"] and "/M_ALT" in url:
                return self._r({"error": {"message": "(#100) metric views not supported", "code": 100}}, 400)
            werte = {"reach": 840, "likes": 31, "comments": 4, "saved": 7, "shares": 3, "views": 1210, "replies": 1}
            return self._r({"data": [{"name": n, "period": "lifetime", "values": [{"value": werte[n]}]}
                                     for n in params["metric"].split(",")]})
        if (params or {}).get("fields") == "like_count,comments_count":
            return self._r({"like_count": 29, "comments_count": 4, "id": url.rsplit("/", 1)[-1]})
        if "fields" in (params or {}) and params["fields"].startswith("status_code"):
            return self._r({"status_code": "FINISHED"})
        if (params or {}).get("fields") == "followers_count,fan_count":
            return self._r({"followers_count": 77, "fan_count": 70})
        if (params or {}).get("fields", "").startswith("reactions"):
            if "/V9" in url:
                return self._r({"error": {"message": "nicht gefunden"}}, 400)
            return self._r({"reactions": {"summary": {"total_count": 5}}, "comments": {"summary": {"total_count": 2}},
                            "shares": {"count": 1}})
        if (params or {}).get("fields") == "permalink":
            return self._r({"permalink": "https://www.instagram.com/p/ABC/"})
        return self._r({"error": {"message": "unbekannt " + url}}, 400)

    def post(self, url, data=None, files=None, headers=None, timeout=None):
        self.aufrufe.append(("POST", url, data if isinstance(data, dict) else {"bytes": len(data or b"")},
                             files, headers))
        if self.fehler_bei and self.fehler_bei in url:
            return self._r({"error": {"message": "Testfehler", "code": 1}}, 400)
        self.n += 1
        if url == "https://api.instagram.com/oauth/access_token":
            return self._r({"access_token": "IGKURZ", "user_id": 1789})
        if url.endswith("/video_reels") and data.get("upload_phase") == "start":
            return self._r({"video_id": "V9", "upload_url": "https://rupload.facebook.com/video-upload/v24.0/V9"})
        if "rupload" in url or url.endswith("/video_reels") or url.endswith("/photo_stories"):
            return self._r({"success": True, "post_id": "123_S"})
        if url.endswith("/photos"):
            return self._r({"id": f"F{self.n}", "post_id": f"123_{self.n}"})
        if url.endswith("/feed"):
            return self._r({"id": f"123_FEED{self.n}"})
        if url.endswith("/media"):
            return self._r({"id": f"C{self.n}"})
        if url.endswith("/media_publish"):
            return self._r({"id": f"M{self.n}"})
        return self._r({"error": {"message": "unbekannt " + url}}, 400)


@pytest.fixture
def fake_meta(monkeypatch):
    f = FakeMeta()
    monkeypatch.setattr(meta.requests, "get", f.get)
    monkeypatch.setattr(meta.requests, "post", f.post)
    for k, v in {"META_APP_ID": "app1", "META_APP_SECRET": "geheim1", "INSTAGRAM_APP_ID": "ig1",
                 "INSTAGRAM_APP_SECRET": "geheim2", "RAILWAY_PUBLIC_DOMAIN": "agent.example.app"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(reel, "als_bytes", lambda post, tiktok=False: b"\x00\x00\x00\x18ftypmp42-video")
    return f


def _verbinde(dienst):
    r = client.get(f"/meta/verbinden/{dienst}", headers=AUTH, follow_redirects=False)
    assert r.status_code == 302
    state = _pq(_up(r.headers["location"]).query)["state"][0]
    return client.get(f"/meta/rueckruf/{dienst}?code=abc&state={state}", headers=AUTH, follow_redirects=False), r


def test_posten_einstellungen_und_ohne_app(monkeypatch):
    for k in ("META_APP_ID", "META_APP_SECRET", "INSTAGRAM_APP_ID", "INSTAGRAM_APP_SECRET"):
        monkeypatch.delenv(k, raising=False)
    d = client.get("/posten", headers=AUTH).json()
    assert d["einstellungen"]["an"] is False and d["einstellungen"]["sprache"] == "en"
    assert d["einstellungen"]["zeiten"] == {"story": "09:00", "post": "12:30", "reel": "19:00", "reel2": "19:30"}
    assert d["verbindungen"]["facebook"] == {"eingerichtet": False, "verbunden": False, "name": None, "laeuft_ab": None,
                                             "rueckruf_url": d["verbindungen"]["facebook"]["rueckruf_url"]}
    assert client.get("/meta/verbinden/facebook", headers=AUTH, follow_redirects=False).status_code == 409
    r = client.put("/posten/einstellungen", json={"zeiten": {"reel": "20:15"}, "modus": "freigabe", "sprache": "xx"}, headers=AUTH)
    e = r.json()["einstellungen"]
    assert e["zeiten"]["reel"] == "20:15" and e["zeiten"]["story"] == "09:00" and e["modus"] == "freigabe" and e["sprache"] == "en"
    assert client.put("/posten/einstellungen", json={"zeiten": {"post": "25:99"}}, headers=AUTH).status_code == 400


def test_meta_verbinden(fake_meta):
    r, start = _verbinde("facebook")
    assert start.headers["location"].startswith("https://www.facebook.com/v24.0/dialog/oauth?")
    assert "redirect_uri=https%3A%2F%2Fagent.example.app%2Fmeta%2Frueckruf%2Ffacebook" in start.headers["location"]
    assert r.headers["location"] == "/?verbunden=facebook#posten"
    v = client.get("/posten", headers=AUTH)
    assert v.json()["verbindungen"]["facebook"]["name"] == "Soraya Luxury Astrology"
    assert "SEITE" not in v.text and "LANG" not in v.text                      # Zugaenge nie ans Dashboard
    assert meta.zugang("facebook")["seite_id"] == "123"
    r, start = _verbinde("instagram")
    assert start.headers["location"].startswith("https://www.instagram.com/oauth/authorize?")
    assert "instagram_business_content_publish" in _pq(_up(start.headers["location"]).query)["scope"][0]
    assert r.headers["location"] == "/?verbunden=instagram#posten"
    assert meta.zugang("instagram")["konto_id"] == "1789" and meta.zugang("instagram")["token"] == "IGLANG"
    # gefaelschter oder alter state
    r = client.get("/meta/rueckruf/facebook?code=abc&state=facebook.1.x.falsch", headers=AUTH, follow_redirects=False)
    assert "verbindungsfehler=" in r.headers["location"]
    r = client.get("/meta/rueckruf/instagram?error=access_denied&error_description=Abgebrochen", headers=AUTH, follow_redirects=False)
    assert "Abgebrochen" in r.headers["location"]
    # verlaengern kurz vor Ablauf
    z = meta.zugang("instagram"); z["laeuft_ab"] = int(time.time()) + 86400; db.setze_einstellung("meta_instagram", z)
    assert meta.instagram_verlaengern() is True and meta.zugang("instagram")["token"] == "IGNEU"
    assert meta.instagram_verlaengern() is False
    assert client.post("/meta/trennen/facebook", headers=AUTH).status_code == 200
    assert client.get("/posten", headers=AUTH).json()["verbindungen"]["facebook"]["verbunden"] is False


def _um(h, m=0, tag=None):
    return _dt.combine(tag or HEUTE, _time(h, m), tzinfo=himmel.WIEN)


def test_automatisch_posten(fake_meta, frische_db, monkeypatch):
    monkeypatch.setattr(posten, "KARUSSELL_TAGE", tuple(range(7)))     # unabhaengig vom Wochentag: Feed-Post als Bild
    _verbinde("facebook"); _verbinde("instagram")
    tagesplan.erstelle("en"); tagesplan.erstelle("de")
    assert posten.durchlauf(_um(8)) == {"an": False}                      # Hauptschalter aus: nichts
    posten.speichere_einstellungen({"an": True})
    r = posten.durchlauf(_um(8))
    assert r["geplant"] == 6 and r["ausgefuehrt"] == []                   # nur EN: 3 Posts x 2 Plattformen
    vorher = len(fake_meta.aufrufe)
    r = posten.durchlauf(_um(12, 31))
    assert sorted(x["status"] for x in r["ausgefuehrt"]) == ["fertig"] * 4   # Story + Feed-Post
    neu = fake_meta.aufrufe[vorher:]
    fb_fotos = [a for a in neu if a[1].endswith("/123/photos")]
    assert len(fb_fotos) == 2 and any(a[2].get("published") == "false" for a in fb_fotos)
    feed = next(a for a in fb_fotos if "message" in a[2])
    assert "http" not in feed[2]["message"] and feed[2]["access_token"] == "SEITE" and feed[3]["source"][2] == "image/jpeg"
    ig = [a for a in neu if a[1].endswith("/1789/media")]
    assert {a[2].get("media_type") for a in ig} == {"STORIES", None}
    bild_url = next(a for a in ig if a[2].get("media_type") is None)[2]["image_url"]
    assert bild_url.startswith("https://agent.example.app/oeffentlich/medien/") and bild_url.endswith(".jpg")
    # Instagram holt das Bild ohne Anmeldung, aber nur mit gueltiger Signatur
    pfad = _up(bild_url).path
    b = client.get(pfad)
    assert b.status_code == 200 and b.headers["content-type"] == "image/jpeg"
    assert client.get(pfad.replace("-feed-", "-story-")).status_code == 404
    assert client.get(pfad[:-8] + "00000000.jpg").status_code == 404
    gepostet = [p for p in db.lade_posts(von=HEUTE, bis=HEUTE) if p["sprache"] == "en" and p["status"] == "gepostet"]
    assert {p["art"] for p in gepostet} == {"post", "story"}
    # Reel stoppen -> geht nicht raus
    reel_post = next(p for p in db.lade_posts(von=HEUTE, bis=HEUTE) if p["sprache"] == "en" and p["art"] == "reel")
    client.patch(f"/content/{reel_post['id']}", json={"status": "gestoppt"}, headers=AUTH)
    assert posten.durchlauf(_um(19, 1))["ausgefuehrt"] == []
    termine = client.get("/posten", headers=AUTH).json()["termine"]
    assert sorted(t["status"] for t in termine if t["post_id"] == reel_post["id"]) == ["abgebrochen", "abgebrochen"]
    assert sum(t["status"] == "fertig" for t in termine) == 4
    # "Jetzt posten" (Reel auf Facebook: start -> rupload -> finish)
    client.patch(f"/content/{reel_post['id']}", json={"status": "entwurf"}, headers=AUTH)
    r = client.post("/posten/jetzt", json={"post_id": reel_post["id"], "plattform": "facebook"}, headers=AUTH)
    assert r.status_code == 200 and r.json()["ergebnis"]["url"].endswith("/reel/V9")
    up = next(a for a in fake_meta.aufrufe if "rupload" in a[1])
    assert up[4]["Authorization"] == "OAuth SEITE" and up[4]["offset"] == "0" and up[2]["bytes"] > 10
    fin = [a for a in fake_meta.aufrufe if a[1].endswith("/video_reels") and a[2].get("upload_phase") == "finish"][-1]
    assert fin[2]["video_state"] == "PUBLISHED" and "#" in fin[2]["description"]
    assert client.post("/posten/jetzt", json={"post_id": reel_post["id"], "plattform": "facebook"}, headers=AUTH).status_code == 400
    r = client.post("/posten/jetzt", json={"post_id": reel_post["id"], "plattform": "instagram"}, headers=AUTH)
    ig_reel = [a for a in fake_meta.aufrufe if a[1].endswith("/1789/media")][-1][2]
    assert ig_reel["media_type"] == "REELS" and ig_reel["video_url"].endswith(".mp4") and ig_reel["share_to_feed"] == "true"
    v = client.get(_up(ig_reel["video_url"]).path)
    assert v.status_code == 200 and v.headers["content-type"] == "video/mp4"
    assert db.lade_post(reel_post["id"])["status"] == "gepostet"


def test_posten_fehler_wiederholung_freigabe_verspaetung(monkeypatch, frische_db):
    monkeypatch.setattr(posten, "KARUSSELL_TAGE", tuple(range(7)))    # unabhaengig vom Wochentag (kein Diashow-Reel)
    f = FakeMeta(fehler_bei="/123/photos")
    monkeypatch.setattr(meta.requests, "get", f.get)
    monkeypatch.setattr(meta.requests, "post", f.post)
    for k, v in {"META_APP_ID": "a", "META_APP_SECRET": "b", "INSTAGRAM_APP_ID": "c", "INSTAGRAM_APP_SECRET": "d"}.items():
        monkeypatch.setenv(k, v)
    _verbinde("facebook")
    tagesplan.erstelle("en")
    posten.speichere_einstellungen({"an": True, "plattformen": {"instagram": False}})
    r = posten.durchlauf(_um(12, 31))
    assert [x["status"] for x in r["ausgefuehrt"]] == ["fehler", "fehler"] and "Testfehler" in r["ausgefuehrt"][0]["fehler"]
    assert posten.durchlauf(_um(12, 32))["ausgefuehrt"] == []           # erst nach 15 Minuten wieder
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        c.execute("update soraya_veroeffentlichungen set aktualisiert = now() - interval '20 minutes'")
    f.fehler_bei = None
    assert [x["status"] for x in posten.durchlauf(_um(12, 50))["ausgefuehrt"]] == ["fertig", "fertig"]
    # Freigabe-Modus: Entwurf wartet, freigegeben geht raus
    posten.speichere_einstellungen({"modus": "freigabe"})
    assert posten.durchlauf(_um(19, 5))["ausgefuehrt"] == []
    reel_post = next(p for p in db.lade_posts(von=HEUTE, bis=HEUTE) if p["art"] == "reel")
    db.aendere_post(reel_post["id"], {"status": "freigegeben"})
    assert [x["status"] for x in posten.durchlauf(_um(19, 6))["ausgefuehrt"]] == ["fertig"]
    # mehr als 12 Stunden zu spaet -> verpasst
    tagesplan.erstelle("en", tag=HEUTE + timedelta(days=1))
    posten.speichere_einstellungen({"modus": "auto"})
    posten.durchlauf(_um(8, 0, HEUTE + timedelta(days=1)))
    r = posten.durchlauf(_um(23, 30, HEUTE + timedelta(days=1)))
    termine = db.lade_veroeffentlichungen(_um(0, 0, HEUTE + timedelta(days=1)), _um(23, 59, HEUTE + timedelta(days=1)))
    assert {t["art"]: t["status"] for t in termine}["story"] == "verpasst"
    assert {t["art"]: t["status"] for t in termine}["reel"] == "fertig"


# ---------------------------------------------------------------- Redaktion: Formate, Pruefung, Lernen
import redaktion


def test_wochenthemen_und_ereignisse():
    info = himmel.aufbereiten(SKY, HEUTE, "de")          # Vollmond in 2 Tagen: noch kein Ereignis-Tag
    montag = date(2026, 11, 2)                          # eine Woche ohne Saisonbeginn und Feiertag
    namen = [redaktion.wochenthema(montag + timedelta(days=i), info)["name"] for i in range(7)]
    assert namen == ["Deine Woche", "Mitmachen", "Ritual", "Astro-Wissen", "Ritual", "Mitmachen", "Rückblick & Vorschau"]
    assert redaktion.wochenthema(montag + timedelta(days=2), info)["aufforderung"]["schluessel"] == "partner"
    # die Sternzeichen und die Liebe bleiben als Variante erhalten
    di, mi = redaktion.wochenthema(montag + timedelta(days=1), info), redaktion.wochenthema(montag + timedelta(days=2), info)
    assert di["variante"] == "Sternzeichen-Check" and "Sternzeichen" in di["auftrag"]
    assert mi["variante"] == "Herz-Ritual" and "Liebe" in mi["auftrag"]
    assert "Heutiges Format: Mitmachen (Sternzeichen-Check)" in redaktion.thema_text(redaktion.selbsttest(di, []), "Link in Bio")
    assert redaktion.wochenthema(montag + timedelta(days=4), info).get("variante") is None
    morgen_voll = dict(info, vollmond={"datum": "x", "datum_text": "x", "in_tagen": 1})
    t = redaktion.wochenthema(montag, morgen_voll)
    assert t["name"] == "Großes Ereignis: Vollmond morgen" and t["anlass"] == "Vollmond morgen"


def test_qualitaetspruefung():
    gut = tagesplan_antwort("en")["posts"]
    assert [redaktion.pruefe_post(p, "en") for p in gut] == [[], [], []]
    schlecht = dict(gut[0], text="Guaranteed love und mehr: https://x.y " + "word " * 10, hashtags=["love"],
                    titel="Ein viel zu langer Titel mit sehr vielen Wörtern drin")
    b = redaktion.pruefe_post(schlecht, "en")
    assert any(x.startswith("Heikle Versprechen: guaranteed") for x in b)
    assert any("Link" in x for x in b) and any("Deutsche Wörter" in x and "und" in x for x in b)
    assert any("Überschrift zu lang" in x for x in b) and any("Hashtag" in x for x in b) and any("zu kurz" in x for x in b)
    assert redaktion.schwer(b)
    reel_p = dict(gut[1], skript={"hook": "", "einblendungen": ["eins"], "szenen": [], "schluss": ""})
    rb = redaktion.pruefe_post(reel_p, "en")
    assert "Reel ohne Hook" in rb and "Reel braucht 2 bis 4 Einblendungen" in rb
    assert redaktion.pruefe_post(dict(gut[0], text=FEED_TEXT, titel="Vollmond"), "de") == []   # Deutsch darf Deutsch


def test_tagesplan_format_vorbilder_und_meta(frische_db, monkeypatch):
    vorhanden = db.speichere_posts([{"text": "x", "titel": "Drei Zeichen fühlen es", "sprache": "de", "art": "post"}],
                                   quelle="himmel", geplant_fuer=HEUTE - timedelta(days=3))[0]
    stat = {"quellen": {f"p{vorhanden['id']}": {"schritte": {"besuch": 12}, "konten": 2}, "p999999": {"schritte": {"besuch": 50}},
                        "bio-ig": {"schritte": {"besuch": 80}}}}
    monkeypatch.setattr(redaktion, "_CACHE", {"zeit": time.time(), "daten": stat})
    tagesplan.erstelle("de")
    frage, system = frische_db[-1]["frage"], frische_db[-1]["system"]
    thema = redaktion.wochenthema(HEUTE, himmel.aufbereiten(SKY, HEUTE, "de"))
    assert f"Heutiges Format: {thema['name']}" in frage
    if tagesplan.cta_heute(HEUTE):                     # App-Hinweis nur jeden zweiten Tag (Auftrag 09.12.)
        assert thema["aufforderung"]["auftrag"] in frage and "{cta_regel}" not in system
    else:
        assert "Handlungsaufforderung heute: keine" in frage and "HEUTE OHNE App-Hinweis" in system
    assert ("THEMEN-IDEE HEUTE" in frage) == (tagesplan.reel2_format(HEUTE) in tagesplan.THEMEN_FORMATE)
    assert "„Drei Zeichen fühlen es“ (post: 12 Besuche, 2 neue Konten)" in frage
    assert "Floskeln" in system and "Hook" in system and "{link_in_bio}" not in system
    posts = sorted(db.lade_posts(von=HEUTE, bis=HEUTE), key=lambda p: p["id"])
    posts = [p for p in posts if p["geplant_fuer"] == HEUTE]
    assert all(p["meta"]["thema"] == thema["name"] and p["meta"]["pruefung"] == [] for p in posts)
    feed = next(p for p in posts if p["art"] == "post")
    assert feed["meta"]["bild_punkte"] == ["Skorpion: ehrlich sein", "Stier: langsam", "Krebs: Bauchgefühl"]
    assert "bild_punkte" not in next(p for p in posts if p["art"] == "story")["meta"]
    assert client.get(f"/medien/{feed['id']}/bild", headers=AUTH).status_code == 200


def test_korrekturdurchgang(monkeypatch):
    aufrufe = []

    def antworten(system, frage, schema, **kw):
        aufrufe.append(frage)
        a = tagesplan_antwort("en")
        if len(aufrufe) == 1:
            a["posts"][0]["text"] = EN_TEXT + " Guaranteed results und mehr!"
        return a
    monkeypatch.setattr(tagesplan, "frage_json", antworten)
    tagesplan.erstelle("en")
    assert len(aufrufe) == 2 and "Guaranteed" not in aufrufe[0] and "guaranteed" in aufrufe[1].lower()
    assert "Deutsche Wörter" in aufrufe[1]
    feed = next(p for p in db.lade_posts(von=HEUTE, bis=HEUTE) if p["art"] == "post")
    assert feed["meta"]["pruefung"] == [] and "Guaranteed" not in feed["text"]


def test_befund_sperrt_autopost_bis_freigabe(fake_meta, monkeypatch):
    _verbinde("facebook")
    monkeypatch.setattr(tagesplan, "frage_json", lambda *a, **k: dict(tagesplan_antwort("en"), posts=[
        dict(tagesplan_antwort("en")["posts"][0], hashtags=["#x"])] + tagesplan_antwort("en")["posts"][1:]))
    tagesplan.erstelle("en")
    feed = next(p for p in db.lade_posts(von=HEUTE, bis=HEUTE) if p["art"] == "post")
    assert feed["meta"]["pruefung"] and "Hashtag" in " ".join(feed["meta"]["pruefung"])
    posten.speichere_einstellungen({"an": True, "plattformen": {"instagram": False}})
    r = posten.durchlauf(_um(12, 40))
    # nur ein Hashtag ist eine Kleinigkeit: Story und Feed-Post gehen beide raus
    assert [x["status"] for x in r["ausgefuehrt"]] == ["fertig", "fertig"]


def test_ernster_befund_sperrt_autopost_bis_freigabe(fake_meta, monkeypatch):
    _verbinde("facebook")
    monkeypatch.setattr(tagesplan, "frage_json", lambda *a, **k: dict(tagesplan_antwort("en"), posts=[
        dict(tagesplan_antwort("en")["posts"][0], text=tagesplan_antwort("en")["posts"][0]["text"] + " Guaranteed luck!")]
        + tagesplan_antwort("en")["posts"][1:]))
    tagesplan.erstelle("en")
    feed = next(p for p in db.lade_posts(von=HEUTE, bis=HEUTE) if p["art"] == "post")
    assert redaktion.schwer(feed["meta"]["pruefung"])
    posten.speichere_einstellungen({"an": True, "plattformen": {"instagram": False}})
    r = posten.durchlauf(_um(12, 40))
    assert [x["status"] for x in r["ausgefuehrt"]] == ["fertig"]          # nur die Story; Feed-Post wartet
    client.patch(f"/content/{feed['id']}", json={"status": "freigegeben"}, headers=AUTH)
    assert [x["status"] for x in posten.durchlauf(_um(12, 45))["ausgefuehrt"]] == ["fertig"]


def test_tagesplan_sprachen_im_dashboard(monkeypatch):
    monkeypatch.delenv("TAGESPLAN_SPRACHEN", raising=False)
    assert client.get("/tagesplan", headers=AUTH).json()["sprachen"] == ["de", "en", "hu", "it"]
    assert client.put("/tagesplan/sprachen", json={"sprachen": ["EN", "xx"]}, headers=AUTH).json() == {"sprachen": ["en"]}
    assert client.get("/tagesplan", headers=AUTH).json()["sprachen"] == ["en"]
    assert client.put("/tagesplan/sprachen", json={"sprachen": []}, headers=AUTH).status_code == 400
    monkeypatch.setenv("TAGESPLAN_AUTO", "1")      # im Test sonst gesperrt
    tagesplan.automatik_setzen(True)
    assert [x["sprache"] for x in tagesplan.pruefe_faellige(jetzt_stunde=12)] == ["en", "en"]


# ---------------------------------------------------------------- Looks je Format
import medien as _medien


def test_looks_je_format():
    z = _medien.zeichen_aus_text
    assert [z("Scorpio: x"), z("Skorpió – y"), z("scorpione"), z("Skorpion"), z("Leone: a"), z("Leo"), z("Leonardo"), z("")] \
        == [7, 7, 7, 7, 4, 4, None, None]
    st = _medien.stil({"art": "post", "sprache": "en", "meta": {"thema": "Sternzeichen im Fokus",
                       "bild_punkte": ["Scorpio: a", "Taurus: b", "Cancer: c"]}})
    assert st["aufbau"] == "zeichen" and st["palette"] == "zeichen" and st["label"] == "Signs in focus"
    st = _medien.stil({"art": "post", "sprache": "hu", "meta": {"thema": "Ritual", "bild_punkte": ["Gyújts gyertyát", "Írj", "Olvasd"]}})
    assert st["aufbau"] == "schritte" and st["palette"] == "ritual" and st["label"] == "Rituálé"
    assert _medien.stil({"art": "post", "meta": {"thema": "Liebe & Beziehung"}})["aufbau"] == "liebe"
    # Story ohne Symbol: nicht mehr jeden Tag der gleiche Mond, sondern ein Symbol (wechselt je Tag)
    assert _medien.stil({"art": "story", "meta": {"thema": "Liebe & Beziehung"}})["aufbau"] == "symbol"
    assert _medien.stil({"art": "post", "meta": {"thema": "Großes Ereignis: Vollmond morgen"}})["layout"] == "ereignis"
    assert _medien.stil({"art": "post", "meta": {}}) == {"layout": "mond", "aufbau": "mond", "palette": "nacht",
                                                         "label": None, "punkte": [], "zeichen": None, "symbol": None,
                                                         "rahmen": "siegel", "bild3d": None}
    # eigene Aufbauten je Format: Wochenleiste, Zitat, Umfrage, grosses Zeichen zum Saisonbeginn
    assert _medien.stil({"art": "post", "meta": {"thema": "Deine Woche"}})["aufbau"] == "woche"
    assert _medien.stil({"art": "post", "meta": {"thema": "Rückblick & Vorschau"}})["aufbau"] == "zitat"
    assert _medien.stil({"art": "post", "meta": {"thema": "Mitmachen", "bild_punkte": ["A", "B"]}})["aufbau"] == "umfrage"
    saison = _medien.stil({"art": "post", "meta": {"thema": "Großes Ereignis: Skorpion-Saison beginnt"}})
    assert saison["aufbau"] == "glyphe" and saison["zeichen"] == 7
    assert _medien.mond_am(date(2026, 10, 26))[0] == 4 and _medien.mond_am(date(2026, 11, 9))[0] == 0
    basis = {"phase_index": 1, "beleuchtung": 12, "datum_kurz": "15. Oktober", "mond_phase": "Sichel", "mond_zeichen": "Skorpion"}
    for thema, punkte in (("Sternzeichen im Fokus", ["Skorpion: ehrlich", "Stier: langsam", "Krebs: Bauch"]),
                          ("Ritual", ["Kerze", "Wunsch", "Lesen"]), ("Liebe & Beziehung", []), ("Astro-Wissen", []),
                          ("Mitmachen", []), ("Mitmachen", ["Ja", "Nein", "Vielleicht"]), ("Deine Woche", []),
                          ("Rückblick & Vorschau", []), ("Großes Ereignis: Skorpion-Saison beginnt", [])):
        for f in ("feed", "story"):
            im = _medien.bild({"id": 3, "art": "post", "titel": "T", "untertitel": "U",
                               "meta": basis | {"thema": thema, "bild_punkte": punkte}}, f)
            assert im.size == (1080, 1350 if f == "feed" else 1920)
    # Farbwelt sichtbar verschieden (Liebe roetlicher als Wissen)
    liebe = _medien._verlauf_hintergrund(1080, 1350, "liebe").getpixel((540, 20))
    wissen = _medien._verlauf_hintergrund(1080, 1350, "wissen").getpixel((540, 20))
    assert liebe[0] > wissen[0] and wissen[2] > liebe[2]


def test_reel_wort_fuer_wort_und_medaillon():
    karte, kaesten = reel._textkarte("Scorpio: say what you mean", breite=900, groesse=78, name="cormorant",
                                     farbe="#F6E3B4")
    assert len(kaesten) == 1 + 4 and karte.height > 190          # Kopf (Medaillon) + 4 Woerter
    halb = reel._wort_fuer_wort(karte, kaesten, 0.3)
    voll = reel._wort_fuer_wort(karte, kaesten, 1.0)
    assert voll is karte and sum(halb.getchannel("A").getdata()) < sum(karte.getchannel("A").getdata())
    ohne, k2 = reel._textkarte("Just words here", breite=900, groesse=78, name="cormorant", farbe="#F6E3B4")
    assert len(k2) == 3


def test_reel_tiktok_fassung_kurz_und_still(tmp_path):
    import subprocess
    post = {"id": 5, "art": "reel", "sprache": "en", "titel": "T", "meta": {"thema": "Astro-Wissen", "phase_index": 4},
            "skript": {"hook": "Mercury retrograde starts tomorrow.", "einblendungen": ["Back up your files.",
                       "Double-check every message.", "Old friends may call."], "schluss": "Your free horoscope"}}
    zeilen, _ = reel.texte(post)
    _, _, lang = reel.zeitplan(zeilen)
    _, _, kurz = reel.zeitplan(zeilen[:reel.TIKTOK_ZEILEN], reel.TIKTOK_ENDE)
    assert kurz < lang and 6 <= kurz <= 10.5
    ziel = str(tmp_path / "tt.mp4")
    r = reel.erstelle(post, ziel, tiktok=True)
    assert r["sekunden"] == round(kurz, 1)
    out = subprocess.run([reel.ffmpeg_pfad(), "-i", ziel, "-af", "volumedetect", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    assert "max_volume: -91" in out or "max_volume: -inf" in out      # Tonspur da, aber still


# ---------------------------------------------------------------- Claude-Anbindung
class FakeClient:
    def __init__(self, antworten):
        self.antworten = list(antworten)
        self.aufrufe = []
        self.messages = SimpleNamespace(create=self._create("messages"))
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create("beta")))

    def _create(self, weg):
        def create(**kw):
            self.aufrufe.append((weg, kw))
            return self.antworten.pop(0)
        return create


def antwort(text, stop="end_turn", **extra):
    return SimpleNamespace(stop_reason=stop, content=[SimpleNamespace(type="text", text=text)], **extra)


def test_claude_strukturiert_mit_fallback(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_MODEL", raising=False)
    fake = FakeClient([antwort('{"a": 1}')])
    monkeypatch.setattr(claude, "_client", fake)
    assert claude.frage_json("S", "F", {"type": "object"}, effort="low") == {"a": 1}
    weg, kw = fake.aufrufe[0]
    assert weg == "beta" and kw["model"] == "claude-opus-5-5" and kw["fallbacks"] == "default"
    assert kw["betas"] == ["server-side-fallback-2026-07-01"]
    assert kw["output_config"] == {"effort": "low", "format": {"type": "json_schema", "schema": {"type": "object"}}}
    assert "thinking" not in kw


def test_claude_altes_modell_ohne_strukturausgabe(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_MODEL", "claude-haiku-4-5")
    fake = FakeClient([antwort('```json\n{"b": 2}\n```')])
    monkeypatch.setattr(claude, "_client", fake)
    assert claude.frage_json("S", "F", {"type": "object"}) == {"b": 2}
    weg, kw = fake.aufrufe[0]
    assert weg == "messages" and "output_config" not in kw and "Schema" in kw["system"]


def test_claude_ablehnung_und_abgeschnitten(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_MODEL", "claude-sonnet-5")
    fake = FakeClient([antwort("", stop="refusal", stop_details=SimpleNamespace(category="cyber")),
                       antwort("{", stop="max_tokens")])
    monkeypatch.setattr(claude, "_client", fake)
    with pytest.raises(RuntimeError, match="abgelehnt.*cyber"):
        claude.frage_json("S", "F", {})
    with pytest.raises(RuntimeError, match="abgeschnitten"):
        claude.frage_json("S", "F", {})
    assert fake.aufrufe[0][0] == "messages"  # Sonnet 5: kein server-seitiger Fallback


def test_claude_websuche_mit_pause(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_MODEL", "claude-sonnet-5")
    fake = FakeClient([antwort("Teil 1", stop="pause_turn"), antwort("Teil 2")])
    monkeypatch.setattr(claude, "_client", fake)
    assert claude.suche_text("S", "F") == "Teil 1\nTeil 2"
    kw = fake.aufrufe[0][1]
    assert kw["tools"][0]["type"] == "web_search_20260209"
    assert fake.aufrufe[1][1]["messages"][-1]["role"] == "assistant"
    monkeypatch.setenv("ANTHROPIC_MODEL", "claude-haiku-4-5")
    fake = FakeClient([antwort("x")])
    monkeypatch.setattr(claude, "_client", fake)
    claude.suche_text("S", "F")
    assert fake.aufrufe[0][1]["tools"][0]["type"] == "web_search_20250305" and "output_config" not in fake.aufrufe[0][1]


def test_claude_ohne_schluessel(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    monkeypatch.setattr(claude, "_client", None)
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        claude.frage_json("S", "F", {})


def test_facebook_text_ohne_bio():
    p = {"id": 7, "art": "post", "sprache": "en", "text": "Your chart awaits. Link in bio ✨", "hashtags": "#astro"}
    fb = posten.text_fuer(p, "facebook")
    assert "bio" not in fb.lower() and "http" not in fb and "link at the top" not in fb   # kein Link-Hinweis im Text
    assert "bio" not in posten.text_fuer(p, "instagram").lower()
    de = posten.text_fuer({**p, "sprache": "de", "text": "Neumond im Skorpion.\n\nDein Horoskop: Link in Bio"}, "facebook")
    assert "Bio" not in de and "Link" not in de and de.startswith("Neumond im Skorpion.")
    assert "Link oben auf unserer Seite" in posten._ohne_bio("Dein Horoskop: Link in Bio", "de")   # mitten im Satz: ersetzt
    viele = {**p, "hashtags": "#a1 #b2 #c3 #d4 #e5"}
    assert posten.text_fuer(viele, "facebook").split("\n\n")[-1].count("#") == 5      # 3-5 mit #soraya (Auftrag 09.12.)
    lang = {**p, "text": "Hook hier?\n\n" + "Ein langer Absatz. " * 12 + "\n\nNoch einer.\n\nWelches Zeichen bist du? 👇"}
    assert posten.text_fuer(lang, "facebook").startswith("Hook hier? 🌙\n\nWelches Zeichen bist du? 👇")    # nur Hook + Frage (+ Emoji)
    assert posten.text_fuer(viele, "instagram").endswith("#a1 #soraya #b2 #c3 #d4")  # 5: max. auf Instagram, #soraya immer


def test_post_link_mit_sternzeichen():
    p = {"id": 9, "art": "post", "sprache": "de", "titel": "Skorpion – deine Woche", "text": "Hallo"}
    assert posten.post_link(p).endswith("?q=p9&lang=de&z=sco")
    assert "http" not in posten.text_fuer(p, "facebook")                 # Facebook: kein Link im Text
    ohne = posten.post_link({**p, "titel": "Neumond heute"})
    assert ohne.endswith("?q=p9&lang=de") and "&z=" not in ohne


def test_instagram_bio_hinweis(monkeypatch):
    monkeypatch.setattr(meta, "zugang", lambda d: {"name": "soraya.astroguide"})
    p = {"id": 7, "art": "post", "sprache": "en", "text": "Your chart awaits. Link in bio ✨", "hashtags": "#astro"}
    ig = posten.text_fuer(p, "instagram")
    assert "bio" not in ig.lower() and "@soraya" not in ig and "🔗" not in ig     # kein Link-Hinweis (Wunsch)
    reel = posten.text_fuer({**p, "art": "reel", "sprache": "hu", "text": "Mit hoz a hét?"}, "instagram")
    assert "bióban" not in reel and "@soraya" not in reel
    assert "sorayaluxuryastroguide.com" not in ig and "sorayaluxuryastroguide.com" not in reel   # keine Adresse im Text (Reichweite)
    assert "@soraya" not in posten.text_fuer({**p, "art": "story"}, "instagram")
    fb = posten.text_fuer(p, "facebook")
    assert "@soraya" not in fb and "🔗" not in fb and "http" not in fb
    assert "oldalunk tetején" not in posten.text_fuer({**p, "sprache": "hu"}, "facebook")


def test_wirkung_facebook_reaktionen(monkeypatch, frische_db):
    monkeypatch.setattr(posten, "KARUSSELL_TAGE", tuple(range(7)))    # unabhaengig vom Wochentag (kein Diashow-Reel)
    f = FakeMeta()
    monkeypatch.setattr(meta.requests, "get", f.get)
    monkeypatch.setattr(meta.requests, "post", f.post)
    for k, v in {"META_APP_ID": "a", "META_APP_SECRET": "b"}.items():
        monkeypatch.setenv(k, v)
    assert client.get("/wirkung/facebook", headers=AUTH).json() == {"verbunden": False, "beitraege": []}
    _verbinde("facebook")
    tagesplan.erstelle("en")
    post = next(p for p in db.lade_posts(von=HEUTE, bis=HEUTE) if p["sprache"] == "en" and p["art"] == "post")
    assert client.post("/posten/jetzt", json={"post_id": post["id"], "plattform": "facebook"}, headers=AUTH).status_code == 200
    d = client.get("/wirkung/facebook", headers=AUTH).json()
    assert d["verbunden"] and len(d["beitraege"]) == 1
    b = d["beitraege"][0]
    assert (b["reaktionen"], b["kommentare"], b["geteilt"]) == (5, 2, 1) and b["post_id"] == post["id"]
    assert d["konto"]["follower"] == 77                                 # Follower der Seite gemerkt (fuers Cockpit)


def test_sprachen_rotation_alle_vier():
    e = {**posten.STANDARD, "sprache": "alle"}
    tage = [HEUTE + timedelta(days=i) for i in range(4)]
    je_tag = [[posten.sprache_fuer(t, a, e) for a in ("story", "post", "reel")] for t in tage]
    assert all(len(set(t)) == 3 for t in je_tag)                      # Story/Feed/Reel: drei verschiedene Sprachen
    alle = [s for t in je_tag for s in t]
    assert {s: alle.count(s) for s in "de en hu it".split()} == {"de": 3, "en": 3, "hu": 3, "it": 3}
    # das zweite Reel bekommt die vierte Sprache: jeden Tag jede Sprache genau einmal
    assert all(sorted(t + [posten.sprache_fuer(d, "reel2", e)]) == ["de", "en", "hu", "it"] for t, d in zip(je_tag, tage))
    assert posten.sprache_fuer(HEUTE, "reel2", {**e, "sprache": "hu"}) == "hu"
    assert posten.benoetigte_sprachen({**e, "sprache": "en"}, tage) == ["en"]
    assert len(posten.benoetigte_sprachen(e, tage[:2])) == 4 or len(posten.benoetigte_sprachen(e, tage[:2])) == 3


def test_planen_mit_rotation(monkeypatch, frische_db):
    for s in ("de", "en", "hu", "it"):
        tagesplan.erstelle(s)
    monkeypatch.setattr(posten, "_aktive_plattformen", lambda e: ["facebook"])
    e = posten.speichere_einstellungen({"sprache": "alle"})
    assert e["sprache"] == "alle"
    jetzt = datetime.now(himmel.WIEN).replace(hour=6, minute=0)
    posten.planen(e, jetzt)                       # das Speichern der Sprache plant schon selbst mit
    termine = client.get("/posten", headers=AUTH).json()
    assert len(termine["termine"]) == 3
    heute = {t["art"]: t["sprache"] for t in termine["termine"]}
    assert heute == {k: v for k, v in termine["sprachen_heute"].items() if k != "reel2"} and len(set(heute.values())) == 3
    assert set(termine["sprachen_heute"]) == {"story", "post", "reel", "reel2"}
    posten.speichere_einstellungen({"sprache": "en"})


def test_lernen_punkte_formate_und_vorbilder():
    def post(i, sprache, thema, art="post"):
        return {"id": i, "titel": f"T{i}", "art": art, "sprache": sprache, "meta": {"thema": thema},
                "reaktionen": 0, "kommentare": 0, "geteilt": 0}
    lern = [post(1, "en", "Ritual") | {"reaktionen": 10, "kommentare": 2},
            post(2, "hu", "Ritual") | {"reaktionen": 6},
            post(3, "en", "Astro-Wissen") | {"reaktionen": 1},
            post(4, "de", "Astro-Wissen")]
    stat = {"quellen": {"p4": {"schritte": {"besuch": 4}, "konten": 0}}}
    b = redaktion.bewerte(lambda i: None, statistik=stat, lern_posts=lern)
    assert [e["post"]["id"] for e in b] == [1, 4, 2, 3] and b[1]["punkte"] == 4 * 2
    v = redaktion.gut_angekommen(None, "de", bewertet=b)
    assert v[0].startswith("„T4“ (post, Format Astro-Wissen:") and "EN" in v[1] and len(v) == 3
    erk = redaktion.erkenntnisse(b)
    assert [f["name"] for f in erk["formate"]] == ["Ritual", "Astro-Wissen"]
    t = redaktion.erkenntnis_text(erk)
    assert "Ritual" in t and "Astro-Wissen" in t
    assert redaktion.erkenntnis_text({"formate": erk["formate"][:1]}) == ""
    d = client.get("/wirkung/lernen", headers=AUTH)
    assert d.status_code == 200 and "erkenntnisse" in d.json()


def test_selbsttest_hook_stil_und_aufforderung():
    import random as zufall

    def e(i, stil, auff, punkte, besuche=0, konten=0):
        return {"post": {"id": i, "meta": {"hook_stil": stil, "aufforderung": auff}}, "punkte": punkte,
                "besuche": besuche, "konten": konten}
    namen = [h["schluessel"] for h in redaktion.HOOK_STILE]
    # ohne Messung: Aufforderung bleibt der gewohnte Wechsel, Hook-Stil wird ausprobiert
    t = redaktion.selbsttest(redaktion.wochenthema(HEUTE, {}), [], zufall.Random(1))
    assert t["aufforderung"]["schluessel"] == redaktion.wochenthema(HEUTE, {})["aufforderung"]["schluessel"]
    assert t["hook_stil"]["schluessel"] in namen and t["selbsttest"]["hook_stil"] == "test"
    assert "Hook-Stil heute" in redaktion.thema_text(t, "Link in bio")
    # alle erprobt: meistens die beste, manchmal (neugier) eine andere
    b = [e(i * 10 + k, n, "partner", 30 if n == "szene" else 5) for i, n in enumerate(namen) for k in range(3)]
    wahl = [redaktion.waehle_variante(namen, b, "hook_stil", rnd=zufall.Random(s))["wahl"] for s in range(200)]
    assert 0.7 < wahl.count("szene") / 200 < 0.92 and len(set(wahl)) > 3
    # Aufforderung nach Besuchen/Konten, nicht nach Punkten
    a = [e(i, "frage", k, 50 if k == "chat" else 0, besuche=9 if k == "horoskop" else 1)
         for k in ("mondzeichen", "partner", "horoskop", "chat") for i in range(3)]
    gew = [redaktion.selbsttest(redaktion.wochenthema(HEUTE, {}), a, zufall.Random(s))["aufforderung"]["schluessel"]
           for s in range(100)]
    assert gew.count("horoskop") > 70
    erk = redaktion.erkenntnisse(b + a)
    assert erk["stile"][0]["name"] == "Alltags-Szene" and erk["aufforderungen"]


def test_tagesplan_merkt_selbsttest(frische_db):
    tagesplan.erstelle("en", erzwingen=True)
    posts = [p for p in db.lade_posts(von=HEUTE, bis=HEUTE) if p["sprache"] == "en" and p["geplant_fuer"] == HEUTE]
    stile = {p["meta"].get("hook_stil") for p in posts}
    assert len(stile) == 1 and stile.pop() in redaktion.HOOK_NAMEN
    assert all(p["meta"].get("aufforderung") in redaktion.AUFFORDERUNG_NAMEN for p in posts)
    assert "Hook-Stil heute" in frische_db[-1]["frage"]


def test_punkte_mit_reichweite_und_facebook_reichweite(monkeypatch):
    assert redaktion.punkte(reichweite=250) == 2 and redaktion.punkte(besuche=1, reichweite=99) == 2
    aufrufe = []

    def get(url, **params):
        aufrufe.append(params.get("metric"))
        if params.get("metric") == "post_media_view":
            return {"data": [{"name": "post_media_view", "values": [{"value": 321}]}]}
        raise meta.MetaFehler("veraltet")
    monkeypatch.setattr(meta, "_get", get)
    assert meta.facebook_reichweite("1_2", "T") == 321 and aufrufe == ["post_impressions_unique", "post_media_view"]
    monkeypatch.setattr(meta, "_get", lambda url, **p: (_ for _ in ()).throw(meta.MetaFehler("kein Recht")))
    assert meta.facebook_reichweite("1_2", "T") is None


def test_facebook_reel_reichweite_ueber_video(monkeypatch):
    aufrufe = []

    def get(url, **params):
        aufrufe.append((url.rsplit("/", 1)[-1], params.get("metric")))
        if url.endswith("/video_insights") and params.get("metric") == "fb_reels_total_plays":
            return {"data": [{"values": [{"value": 56329}]}]}
        if url.endswith("/insights") and params.get("metric") == "post_impressions_unique":
            return {"data": [{"values": [{"value": 12}]}]}
        raise meta.MetaFehler("(#100) unbekannte Kennzahl")
    monkeypatch.setattr(meta, "_get", get)
    assert meta.facebook_reichweite("S_P", "T", "V") == 56329           # Reel: Video zuerst
    assert meta.facebook_reichweite("S_P", "T") == 12                   # Feed-Post wie bisher
    assert ("video_insights", "post_impressions_unique") in aufrufe


def test_facebook_reichweite_nicht_nach_einem_fehlschlag_aufhoeren(monkeypatch):
    monkeypatch.setattr(meta, "zugang", lambda pl: {"token": "T", "seite_id": "S"})
    monkeypatch.setattr(meta, "_fb_zahlen_eines", lambda oid, art, seite, tok: ({"reaktionen": 1, "kommentare": 0, "geteilt": 0}, oid))
    werte = iter([None, 500, 700])
    monkeypatch.setattr(meta, "facebook_reichweite", lambda oid, tok, video=None: next(werte))
    out = meta.facebook_reaktionen([{"post_id": i, "extern_id": f"x{i}", "art": "reel"} for i in range(3)])
    assert [o.get("reichweite") for o in out] == [None, 500, 700]


def test_emojis_im_bild():
    import numpy as np
    medien = _medien
    teile = medien._teile("Antworte mit 🔥 oder 🌙 ☀️ 1️⃣ 🚗")
    assert [t for t, emoji in teile if emoji] == ["🔥", "🌙", "☀️"]
    assert "🚗" not in "".join(t for t, _ in teile) and "⃣" not in "".join(t for t, _ in teile)
    assert medien.ohne_emojis("Hallo 🌙 du ✨") == "Hallo du"
    post = {"id": 3, "art": "story", "sprache": "de", "titel": "Feuer liegt in der Luft",
            "text": "Heute zählt Mut. Antworte mit 🔥 oder 🌙", "meta": {"thema": "Mitmachen"}}
    img = medien.bild(post, "story")
    assert img.size == (1080, 1920)
    # irgendwo im Fragekasten muss das Orange der Flamme sein (kein leeres Kaestchen)
    px = np.asarray(img.crop((100, 900, 980, 1500)))
    assert ((px[..., 0] > 220) & (px[..., 1] > 90) & (px[..., 1] < 170) & (px[..., 2] < 80)).sum() > 30


def test_zielgruppe_automatisch_nicht_fremdes_land():
    zeilen = [{"id": 1, "bereich": "Szerelem", "land": "hu", "im_tagesplan": False},
              {"id": 2, "bereich": "Liebe", "land": "at", "im_tagesplan": False}]
    w = tagesplan.zielgruppen_je_sprache(zeilen)
    assert set(w) == {"hu", "de"} and w["hu"]["id"] == 1 and w["de"]["id"] == 2


def test_reel_klang():
    import numpy as np
    import reel
    k = reel.klang(6.0, [0.0, 2.0, 4.0], seed=3)
    assert k.shape == (6 * 48000, 2) and k.dtype == np.int16
    spitze = int(np.abs(k.astype(np.int32)).max())
    assert 5000 < spitze < 12000                      # hoerbar, aber leise und ohne Uebersteuern
    assert abs(int(k[0, 0])) < 200 and abs(int(k[-1, 0])) < 200   # sanft rein und raus


def test_musik_echte_instrumente():
    import numpy as np
    import musik
    import reel
    assert musik.bereit()
    assert musik.stil_fuer({"thema": "Liebe & Beziehung"}) == "romantisch"
    assert musik.stil_fuer({"thema": "Großes Ereignis: Vollmond"}) == "mystisch"
    assert musik.stil_fuer(None) == "himmlisch"
    # ein Ton: richtige Tonhoehe auch zwischen zwei Aufnahmen
    t = musik.ton("harfe", 69, 1.0).astype(np.float64)
    spek = np.abs(np.fft.rfft(t[2400:2400 + 16384] * np.hanning(16384)))
    f = np.fft.rfftfreq(16384, 1 / musik.RATE)
    assert abs(f[np.argmax(spek)] - 440) < 8
    stuecke = {}
    for stil in musik.STILE:
        k = musik.stueck(8.0, [0.2, 3.0], seed=5, stil=stil)
        assert k.shape == (8 * 48000, 2) and k.dtype == np.int16
        x = k.astype(np.float64) / 32767
        rms = np.sqrt(np.mean(x ** 2))
        assert 0.1 < rms < 0.2 and np.abs(x).max() < 0.9          # hoerbar, ohne Uebersteuern
        assert abs(x[0]).max() < 0.01 and abs(x[-1]).max() < 0.01  # sanft rein und raus
        stuecke[stil] = k
    assert (musik.stueck(8.0, [0.2, 3.0], seed=5, stil="lofi") == stuecke["lofi"]).all()      # gleich je Post
    assert not (musik.stueck(8.0, [0.2, 3.0], seed=6, stil="lofi") == stuecke["lofi"]).all()  # anders je Post
    m = reel.musik_fuer({"meta": {"thema": "Ritual"}}, 6.0, [0.0], 3)
    assert m.shape == (6 * 48000, 2)


FOLIEN =[{"titel": "Scorpio", "text": "Say the honest thing first."}, {"titel": "Taurus", "text": "Slow is fine today."},
          {"titel": "Cancer", "text": "Trust the quiet feeling."}]


def test_anlaesse_saison_vollmond_feiertage():
    import anlaesse
    assert anlaesse.ZEICHEN[anlaesse.zeichenwechsel(date(2026, 10, 23))] == "Skorpion"
    assert anlaesse.zeichenwechsel(date(2026, 10, 24)) is None
    assert anlaesse.vollmond_name(date(2026, 10, 26))[1] == "Hunter's Moon"
    assert anlaesse.vollmond_name(date(2026, 9, 26))[1] == "Harvest Moon"
    assert anlaesse.vollmond_name(date(2026, 12, 24))[1] == "Cold Moon"
    t = redaktion.wochenthema(date(2026, 10, 23), {})
    assert t["name"] == "Großes Ereignis: Skorpion-Saison beginnt" and "Geburtstagssaison" in t["auftrag"]
    t = redaktion.wochenthema(date(2026, 10, 22), {})
    assert t["name"] == "Astro-Wissen" and t["hinweise"] == ["Skorpion-Saison beginnt (morgen)"]
    assert "Außerdem steht an" in redaktion.thema_text(t, "Link in bio")
    t = redaktion.wochenthema(date(2026, 10, 26), {"vollmond": {"datum": "2026-10-26", "in_tagen": 0}})
    assert "Jägermond" in t["name"] and "Hunter's Moon" in t["auftrag"]
    assert redaktion.wochenthema(date(2026, 10, 31), {})["name"] == "Großes Ereignis: Halloween (Samhain)"


def test_karussell_bilder_und_posten(fake_meta, monkeypatch):
    monkeypatch.setattr(posten, "KARUSSELL_TAGE", tuple(range(7)))    # unabhaengig vom Wochentag (kein Diashow-Reel)
    def antwort(*a, **k):
        r = tagesplan_antwort("en")
        r["posts"][0] = dict(r["posts"][0], folien=FOLIEN)
        return r
    monkeypatch.setattr(tagesplan, "frage_json", antwort)
    tagesplan.erstelle("en")
    feed = next(p for p in db.lade_posts(von=HEUTE, bis=HEUTE) if p["art"] == "post" and p["sprache"] == "en")
    assert feed["meta"]["folien"] == FOLIEN and _medien.anzahl_bilder(feed) == 5
    assert feed["meta"].get("folge") == 1 or feed["meta"]["thema"].startswith("Großes Ereignis")
    for nr in (2, 5):
        r = client.get(f"/medien/{feed['id']}/folie/{nr}", headers=AUTH)
        assert r.status_code == 200 and r.content[:2] == b"\xff\xd8"
    assert client.get(f"/medien/{feed['id']}/folie/6", headers=AUTH).status_code == 404
    _verbinde("facebook")
    # Facebook: Feed-Post mit Folien geht jeden Tag als Reel aus den Folien (Karussells brachten dort nur 1 %)
    monkeypatch.setattr(posten.paket, "rendere_diashow", lambda p: b"mp4")
    gepostet = []
    monkeypatch.setattr(posten.meta, "poste_facebook", lambda art, text, **k: gepostet.append((art, k)) or {"id": "R1"})
    assert client.post("/posten/jetzt", json={"post_id": feed["id"], "plattform": "facebook"}, headers=AUTH).status_code == 200
    assert gepostet and gepostet[-1][0] == "reel" and gepostet[-1][1]["video"] == b"mp4"
    # oeffentliche Adresse einer Folie (fuer Instagram) liefert das Bild nur mit passender Signatur
    url = posten.medien_url(feed, 3)
    name = url.rsplit("/", 1)[1]
    assert "-folie3-" in name and posten.oeffentliches_medium(name)[1] == "image/jpeg"
    assert posten.oeffentliches_medium(name.replace("folie3", "folie4")) is None


def test_instagram_karussell(fake_meta):
    _verbinde("instagram")
    r = meta.poste_instagram("post", "Text", "https://x/1.jpg", warten_s=5,
                             medien_urls=["https://x/1.jpg", "https://x/2.jpg", "https://x/3.jpg"])
    medien_aufrufe = [a for a in fake_meta.aufrufe if a[0] == "POST" and a[1].endswith("/media")]
    kinder = [a for a in medien_aufrufe if a[2].get("is_carousel_item") == "true"]
    haupt = [a for a in medien_aufrufe if a[2].get("media_type") == "CAROUSEL"]
    assert len(kinder) == 3 and len(haupt) == 1 and haupt[0][2]["children"].count(",") == 2 and r["id"]


def test_luftiger_text_und_hook_pruefung():
    assert posten._luftig("Hook line\nSecond para.\n\n\n\nThird.") == "Hook line\n\nSecond para.\n\nThird."
    lang = {"art": "post", "titel": "T", "untertitel": "", "hashtags": ["#a", "#b", "#c"],
            "text": " ".join(["word"] * 25) + "\n\n" + " ".join(["more"] * 40)}
    assert any(b.startswith("Erste Zeile zu lang") for b in redaktion.pruefe_post(lang, "en"))


def test_bildunterschrift_wie_von_der_redaktion(monkeypatch):
    monkeypatch.setattr(meta, "zugang", lambda d: {"name": "soraya.astroguide"})
    wand = ("Skorpion, Krebs, Fische – heute trifft es euch. " + "Der Mond zieht alles nach oben, was ihr sonst versteckt. " * 4
            + "Welches Zeichen bist du? Schreib es in die Kommentare 👇 Finde dein Mondzeichen – gratis. Link in Bio ✨")
    t = posten._luftig(wand)
    absaetze = t.split("\n\n")
    assert absaetze[0] == "Skorpion, Krebs, Fische – heute trifft es euch."          # Hook allein, < 125 Zeichen
    assert all(len(a) <= posten.ABSATZ_MAX for a in absaetze)                        # kurze Absaetze
    assert absaetze[-1] == "Finde dein Mondzeichen – gratis. Link in Bio ✨"          # Aufforderung am Ende
    assert absaetze[-2] == "Welches Zeichen bist du? Schreib es in die Kommentare 👇"  # Frage allein
    assert posten._luftig("Ein Satz z. B. so. Zwei.") == "Ein Satz z. B. so.\n\nZwei."   # Abkuerzung bleibt
    ig = posten.text_fuer({"id": 3, "art": "post", "sprache": "de", "text": wand, "hashtags": "#a1 #b2 #c3 #d4 #e5 #f6 #g7"}, "instagram")
    assert "Link in Bio" not in ig and ig.split("\n\n")[-1].count("#") == 5 and "#a1" in ig   # ohne Link-Hinweis, max. 5 Hashtags
    b = redaktion.pruefe_post({"art": "post", "titel": "T", "text": "x " * 50, "hashtags": ["#a"] * 6}, "en")
    assert "6 Hashtags (3 bis 5 sinnvoll)" in b and not redaktion.schwer(b)
    lange_folie = {"art": "post", "titel": "T", "text": "x " * 50, "hashtags": ["#a", "#b", "#c"],
                   "_folien": [{"titel": "F", "text": "eins " * 15}]}
    assert "Folien-Text zu lang (max. 14 Wörter)" in redaktion.pruefe_post(lange_folie, "en")
    assert any(x.startswith("Erste Zeile zu lang") for x in redaktion.pruefe_post(
        {"art": "post", "titel": "T", "hashtags": ["#a", "#b", "#c"], "text": "Wort " * 21 + "Ende. " + "x " * 40}, "en"))


def test_bild_feinschliff():
    # Story mit Antwort-Knoepfen: die Anleitung "Antworte mit ..." steht nicht noch einmal im Bild
    assert _medien.ohne_antwort_anleitung("Der Mond macht alles intensiver. Schläfst du schlechter? Antworte mit 🌙 oder ☀️") \
        == "Der Mond macht alles intensiver. Schläfst du schlechter?"
    # ausgeglichener Umbruch: kein einzelnes Wort allein in der letzten Zeile
    font = _medien.schrift("cormorant", 92)
    z = _medien.ausgleichen(font, "Drei Zeichen, die heute fühlen", 900)
    assert len(z) == 2 and min(len(x) for x in z) >= 10
    assert _medien.datumszeile({"datum_kurz": "20. Okt", "mond_phase": "Zunehmende Sichel"}) == "20. Okt  ·  Zunehmende Sichel"


def test_zeit_vorschlaege():
    from datetime import timezone

    def e(i, stunde, punkte):
        return {"post": {"id": i, "art": "post", "meta": {}, "gepostet": datetime(2026, 10, 1, stunde - 2, 30, tzinfo=timezone.utc)},
                "punkte": punkte, "besuche": 0, "konten": 0}
    b = [e(i, 12, 4) for i in range(3)] + [e(10 + i, 19, 12) for i in range(3)]
    erk = redaktion.erkenntnisse(b)
    v = redaktion.zeit_vorschlaege(erk)
    assert v == [{"art": "post", "stunde": 19, "schnitt": 12.0, "statt": 12, "statt_schnitt": 4.0}]
    assert redaktion.zeit_vorschlaege(redaktion.erkenntnisse(b[:4])) == []


class FakeTikTok:
    def __init__(self):
        self.aufrufe = []
        self.status = []
        self.videos = []
        self.liste_fehler = False

    @staticmethod
    def _r(d, code=200):
        return SimpleNamespace(status_code=code, json=lambda: d, text=json.dumps(d))

    def post(self, url, data=None, json=None, headers=None, timeout=None, params=None):
        self.aufrufe.append(("POST", url, data or json))
        if url.endswith("/oauth/token/"):
            return self._r({"access_token": "TT1", "expires_in": 86400, "refresh_token": "R1",
                            "refresh_expires_in": 31536000, "open_id": "o1",
                            "scope": "user.info.basic,video.upload,video.publish,video.list"})
        if url.endswith("/creator_info/query/"):
            return self._r({"data": {"privacy_level_options": ["SELF_ONLY"]}, "error": {"code": "ok"}})
        if url.endswith("/video/init/"):
            return self._r({"data": {"publish_id": "P1", "upload_url": "https://upload.tiktok/x"}, "error": {"code": "ok"}})
        if url.endswith("/status/fetch/"):
            st = self.status.pop(0) if self.status else {"status": "SEND_TO_USER_INBOX"}
            return self._r({"data": st, "error": {"code": "ok"}})
        if url.endswith("/video/list/"):
            if self.liste_fehler:
                return self._r({"error": {"code": "scope_not_authorized", "message": "video.list"}}, 401)
            return self._r({"data": {"videos": self.videos, "has_more": False, "cursor": 0}, "error": {"code": "ok"}})
        return self._r({"error": {"code": "unknown", "message": url}}, 400)

    def get(self, url, params=None, headers=None, timeout=None):
        self.aufrufe.append(("GET", url, params))
        return self._r({"data": {"user": {"display_name": "Soraya"}}, "error": {"code": "ok"}})

    def put(self, url, data=None, headers=None, timeout=None):
        self.aufrufe.append(("PUT", url, {"bytes": len(data or b""), "range": (headers or {}).get("Content-Range")}))
        return self._r({})


def test_tiktok_verbinden_schalter_und_posten(fake_meta, monkeypatch, frische_db):
    import tiktok
    f = FakeTikTok()
    monkeypatch.setattr(tiktok.requests, "post", f.post)
    monkeypatch.setattr(tiktok.requests, "get", f.get)
    monkeypatch.setattr(tiktok.requests, "put", f.put)
    assert client.get("/tiktok/verbinden", headers=AUTH, follow_redirects=False).status_code == 409   # ohne App
    monkeypatch.setenv("TIKTOK_CLIENT_KEY", "ck"); monkeypatch.setenv("TIKTOK_CLIENT_SECRET", "cs")
    r = client.get("/tiktok/verbinden", headers=AUTH, follow_redirects=False)
    assert r.status_code == 302 and "tiktok.com/v2/auth/authorize" in r.headers["location"]
    state = _pq(_up(r.headers["location"]).query)["state"][0]
    r = client.get(f"/tiktok/rueckruf?code=abc&state={state}", headers=AUTH, follow_redirects=False)
    assert r.headers["location"].startswith("/?verbunden=tiktok")
    d = client.get("/posten", headers=AUTH).json()
    assert d["verbindungen"]["tiktok"]["verbunden"] and d["verbindungen"]["tiktok"]["name"] == "Soraya"
    assert "token" not in json.dumps(d["verbindungen"]["tiktok"])
    # Standard: TikTok aus -> nichts geplant
    tagesplan.erstelle("en")
    _verbinde("facebook")
    posten.speichere_einstellungen({"an": True, "plattformen": {"instagram": False}})
    posten.durchlauf(_um(8))
    assert not [t for t in db.lade_veroeffentlichungen(_um(0), _um(23)) if t["plattform"] == "tiktok"]
    # einschalten: nur das Reel geht an TikTok, als Entwurf in den Posteingang
    posten.speichere_einstellungen({"plattformen": {"tiktok": True}})
    posten.durchlauf(_um(18, 59))
    tt = [t for t in db.lade_veroeffentlichungen(_um(0), _um(23)) if t["plattform"] == "tiktok"]
    assert len(tt) == 1 and tt[0]["art"] == "reel"
    posten.durchlauf(_um(19, 1))
    assert any(a[1].endswith("/inbox/video/init/") for a in f.aufrufe)
    put = [a for a in f.aufrufe if a[0] == "PUT"][-1]
    assert put[2]["range"].startswith("bytes 0-")
    # direkt: fragt erst die erlaubte Sichtbarkeit ab (ohne Pruefung nur privat)
    tiktok.poste_video(b"video", "Titel", "direkt")
    init = [a for a in f.aufrufe if a[1].endswith("/post/publish/video/init/")][-1]
    assert init[2]["post_info"]["privacy_level"] == "SELF_ONLY"
    # Feed-Post an TikTok geht nicht
    feed = next(p for p in db.lade_posts(von=HEUTE, bis=HEUTE) if p["art"] == "post")
    assert client.post("/posten/jetzt", json={"post_id": feed["id"], "plattform": "tiktok"}, headers=AUTH).status_code == 400
    assert client.post("/tiktok/trennen", headers=AUTH).status_code == 200
    assert not client.get("/posten", headers=AUTH).json()["verbindungen"]["tiktok"]["verbunden"]


def test_tiktok_token_erneuern(monkeypatch):
    import tiktok
    f = FakeTikTok()
    monkeypatch.setattr(tiktok.requests, "post", f.post)
    monkeypatch.setenv("TIKTOK_CLIENT_KEY", "ck"); monkeypatch.setenv("TIKTOK_CLIENT_SECRET", "cs")
    db.setze_einstellung("tiktok_zugang", {"token": "ALT", "laeuft_ab": int(time.time()) + 60, "refresh": "R0"})
    assert tiktok.gueltiger_token() == "TT1"
    assert f.aufrufe[-1][2]["grant_type"] == "refresh_token" and db.lade_einstellung("tiktok_zugang", {})["refresh"] == "R1"


# ---------------------------------------------------------------- Instagram-Zahlen (Insights)
def test_instagram_zahlen_follower_und_lernen(fake_meta, frische_db):
    _, start = _verbinde("instagram")
    assert "instagram_business_manage_insights" in _pq(_up(start.headers["location"]).query)["scope"][0]
    assert client.get("/posten", headers=AUTH).json()["verbindungen"]["instagram"]["zahlen"] is True
    tagesplan.erstelle("en")
    heute = [p for p in db.lade_posts(von=HEUTE, bis=HEUTE) if p["sprache"] == "en"]
    for art in ("post", "story"):
        p = next(x for x in heute if x["art"] == art)
        assert client.post("/posten/jetzt", json={"post_id": p["id"], "plattform": "instagram"}, headers=AUTH).status_code == 200
    d = client.get("/wirkung/instagram", headers=AUTH).json()
    assert d["verbunden"] and d["recht_fehlt"] is False and d["konto"]["follower"] == 250
    feed = next(b for b in d["beitraege"] if b["art"] == "post")
    assert (feed["reaktionen"], feed["kommentare"], feed["gespeichert"], feed["geteilt"], feed["aufrufe"], feed["reichweite"]) == \
        (29, 4, 7, 3, 1210, 840)
    story = next(b for b in d["beitraege"] if b["art"] == "story")
    assert story["aufrufe"] == 1210 and story["reaktionen"] == 0           # Storys: keine Gefaellt-mir-Zahl
    metrik = [a[2]["metric"] for a in fake_meta.aufrufe if a[1].endswith("/insights")]
    assert "reach,views,shares,replies" in metrik and "reach,likes,comments,saved,shares,views" in metrik
    assert "IGLANG" not in json.dumps(d)
    # gemerkt -> fliesst ins Lernen (gespeichert 3 Punkte, je 100 erreicht 1 Punkt)
    lern = {x["id"]: x for x in db.lade_lern_posts(datetime.now(himmel.WIEN) - timedelta(days=1))}
    fid = feed["post_id"]
    assert lern[fid]["gespeichert"] == 7 and lern[fid]["reichweite"] == 840
    b = {e["post"]["id"]: e for e in redaktion.bewerte(lambda i: None, statistik={})}
    assert b[fid]["punkte"] == 29 + 4 * 3 + 3 * 4 + 7 * 3 + 840 // 100
    assert "7 mal gespeichert" in redaktion._details(b[fid])
    # Follower-Verlauf: Zuwachs gegen vor 7 Tagen
    posten.merke_follower(240, HEUTE - timedelta(days=8))
    fake_meta.follower = 262
    assert client.get("/wirkung/instagram", headers=AUTH).json()["konto"] == {
        "follower": 262, "am": HEUTE.isoformat(), "zuwachs_7": 22}


def test_instagram_ohne_insights_recht(fake_meta, frische_db):
    _verbinde("instagram")
    tagesplan.erstelle("en")
    p = next(x for x in db.lade_posts(von=HEUTE, bis=HEUTE) if x["sprache"] == "en" and x["art"] == "post")
    client.post("/posten/jetzt", json={"post_id": p["id"], "plattform": "instagram"}, headers=AUTH)
    # alte Verbindung (vor dem neuen Recht): Gefaellt mir/Kommentare ja, Insights nicht gefragt, Hinweis
    z = meta.zugang("instagram"); z.pop("angefragt"); z.pop("rechte"); db.setze_einstellung("meta_instagram", z)
    assert client.get("/posten", headers=AUTH).json()["verbindungen"]["instagram"]["zahlen"] is False
    vorher = len(fake_meta.aufrufe)
    d = client.get("/wirkung/instagram", headers=AUTH).json()
    assert d["recht_fehlt"] is True and d["beitraege"][0]["reaktionen"] == 29 and "aufrufe" not in d["beitraege"][0]
    assert not [a for a in fake_meta.aufrufe[vorher:] if a[1].endswith("/insights")]
    # Meta gibt zurueck "keine Berechtigung" (Recht in der App nicht hinzugefuegt): merken, nicht mehr fragen
    _verbinde("instagram")
    fake_meta.ig_insights_fehler = True
    d = client.get("/wirkung/instagram", headers=AUTH).json()
    assert d["recht_fehlt"] is True and d["beitraege"][0]["kommentare"] == 4 and "fehler" not in d["beitraege"][0]
    assert meta.zugang("instagram")["insights_fehlt"] is True
    # Die mitgeschickte Freigaben-Liste ist nicht verlaesslich: angefragt reicht, Meta entscheidet beim Abruf
    assert meta.instagram_zahlen_erlaubt({"token": "x", "rechte": ["instagram_business_basic"], "angefragt": meta.IG_SCOPES}) is True
    assert meta.instagram_zahlen_erlaubt({"token": "x", "rechte": ["instagram_business_basic"], "angefragt": meta.IG_SCOPES,
                                          "insights_fehlt": True, "insights_meldung": "(#10) x"}) is False
    # zu wenige Aufrufe ist KEIN fehlendes Recht: kein Hinweis, keine Sperre, nur noch keine Zahlen
    _verbinde("instagram")
    fake_meta.ig_insights_fehler = "wenig"
    d = client.get("/wirkung/instagram", headers=AUTH).json()
    assert d["recht_fehlt"] is False and not meta.zugang("instagram").get("insights_fehlt")
    assert meta.instagram_zahlen_erlaubt({"token": "x", "angefragt": meta.IG_SCOPES, "insights_fehlt": True,
                                          "insights_meldung": "Meta: (#10) Not enough viewers for the media"}) is True
    # abgelaufene Story / geloeschter Beitrag: nur dieser Beitrag ohne Zahlen, kein Rechte-Hinweis
    _verbinde("instagram")
    fake_meta.ig_insights_fehler = "weg"
    d = client.get("/wirkung/instagram", headers=AUTH).json()
    assert d["recht_fehlt"] is False and not meta.zugang("instagram").get("insights_fehlt")
    # unbekannte Kennzahl -> kurze Liste
    fake_meta.ig_insights_fehler = False
    assert meta.instagram_insights("M_ALT", "post", "T") == {"reach": 840, "saved": 7}


def test_zahlen_alle_6_stunden_alle_plattformen(fake_meta, monkeypatch, frische_db):
    _verbinde("instagram")
    tagesplan.erstelle("en")
    p = next(x for x in db.lade_posts(von=HEUTE, bis=HEUTE) if x["sprache"] == "en" and x["art"] == "reel")
    client.post("/posten/jetzt", json={"post_id": p["id"], "plattform": "instagram"}, headers=AUTH)
    monkeypatch.setattr(posten, "_ZAHLEN", {"zuletzt": 0.0})
    assert posten.aktualisiere_zahlen() == 1                       # Facebook nicht verbunden: Instagram trotzdem
    assert posten.aktualisiere_zahlen() == 0                       # nicht oefter als alle 6 Stunden
    z = db.lade_gemerkte_zahlen("instagram", datetime.now(himmel.WIEN) - timedelta(days=1))[0]
    assert (z["aufrufe"], z["gespeichert"], z["reaktionen"]) == (1210, 7, 29)
    assert redaktion.punkte(gespeichert=2) == 6


# ---------------------------------------------------------------- TikTok: Status, Zahlen, Fehlertexte
def test_tiktok_status_zahlen_und_fehler(fake_meta, monkeypatch, frische_db):
    import tiktok
    f = FakeTikTok()
    monkeypatch.setattr(tiktok.requests, "post", f.post)
    monkeypatch.setattr(tiktok.requests, "get", f.get)
    monkeypatch.setattr(tiktok.requests, "put", f.put)
    monkeypatch.setattr(tiktok.time, "sleep", lambda s: None)
    monkeypatch.setenv("TIKTOK_CLIENT_KEY", "ck"); monkeypatch.setenv("TIKTOK_CLIENT_SECRET", "cs")
    # Standard: ohne video.list (Display API gibt es nicht fuer jede App, sonst scheitert das Verbinden)
    assert "video.list" not in tiktok.SCOPES and tiktok.SCOPES == tiktok.SCOPES_BASIS
    monkeypatch.setattr(tiktok, "SCOPES", tiktok.SCOPES_BASIS + ",video.list")   # wie mit TIKTOK_ZAHLEN=1
    r = client.get("/tiktok/verbinden", headers=AUTH, follow_redirects=False)
    assert "video.list" in _pq(_up(r.headers["location"]).query)["scope"][0]
    state = _pq(_up(r.headers["location"]).query)["state"][0]
    client.get(f"/tiktok/rueckruf?code=abc&state={state}", headers=AUTH, follow_redirects=False)
    v = client.get("/posten", headers=AUTH).json()["verbindungen"]["tiktok"]
    assert v["zahlen"] is True and v["laeuft_ab"] > time.time() + 300 * 86400
    # Status: erst in Arbeit, dann fehlgeschlagen -> klarer Fehler
    f.status = [{"status": "PROCESSING_UPLOAD"}, {"status": "FAILED", "fail_reason": "file_format_check_failed"}]
    with pytest.raises(tiktok.TikTokFehler, match="file_format_check_failed"):
        tiktok.poste_video(b"video", "T", "entwurf")
    # direkt veroeffentlicht: TikTok nennt die Video-ID
    f.status = [{"status": "PUBLISH_COMPLETE", "publicaly_available_post_id": [7444]}]
    assert tiktok.poste_video(b"video", "T", "direkt") == {"id": "7444", "url": "https://www.tiktok.com/@Soraya/video/7444",
                                                           "stand": "PUBLISH_COMPLETE"}
    # verstaendliche Fehlermeldung
    with pytest.raises(tiktok.TikTokFehler, match="5 Entwürfe"):
        tiktok._antwort(SimpleNamespace(status_code=403, json=lambda: {"error": {"code": "spam_risk_too_many_pending_share",
                                                                                   "message": "x"}}, text=""))
    # Zahlen: Reel als Entwurf geschickt, spaeter selbst gepostet -> Zuordnung ueber die Zeit
    tagesplan.erstelle("en")
    reel_post = next(p for p in db.lade_posts(von=HEUTE, bis=HEUTE) if p["sprache"] == "en" and p["art"] == "reel")
    assert client.post("/posten/jetzt", json={"post_id": reel_post["id"], "plattform": "tiktok"}, headers=AUTH).status_code == 200
    jetzt = int(time.time())
    f.videos = [{"id": "1", "title": "alt", "create_time": jetzt - 9 * 86400, "view_count": 999},
                {"id": "2", "title": "Two nights", "create_time": jetzt + 3600, "view_count": 512, "like_count": 40,
                 "comment_count": 5, "share_count": 2, "share_url": "https://www.tiktok.com/@soraya/video/2"}]
    d = client.get("/wirkung/tiktok", headers=AUTH).json()
    assert d["recht_fehlt"] is False and len(d["beitraege"]) == 1
    b = d["beitraege"][0]
    assert (b["post_id"], b["aufrufe"], b["reaktionen"], b["kommentare"], b["geteilt"]) == (reel_post["id"], 512, 40, 5, 2)
    lern = {x["id"]: x for x in db.lade_lern_posts(datetime.now(himmel.WIEN) - timedelta(days=1))}
    assert lern[reel_post["id"]]["reaktionen"] == 40 and lern[reel_post["id"]]["reichweite"] == 0
    # Recht fehlt (alte Verbindung ohne video.list)
    f.liste_fehler = True
    d = client.get("/wirkung/tiktok", headers=AUTH).json()
    assert d["recht_fehlt"] is True
    assert client.get("/posten", headers=AUTH).json()["verbindungen"]["tiktok"]["zahlen"] is False


def test_tiktok_refresh_abgelaufen_und_im_zeitplan(monkeypatch):
    import tiktok
    f = FakeTikTok()
    monkeypatch.setattr(tiktok.requests, "post", f.post)
    monkeypatch.setenv("TIKTOK_CLIENT_KEY", "ck"); monkeypatch.setenv("TIKTOK_CLIENT_SECRET", "cs")
    db.setze_einstellung("tiktok_zugang", {"token": "ALT", "laeuft_ab": int(time.time()) + 60, "refresh": "R0",
                                           "refresh_ab": int(time.time()) - 10})
    with pytest.raises(tiktok.TikTokFehler, match="neu verbinden"):
        tiktok.gueltiger_token()
    db.setze_einstellung("tiktok_zugang", {"token": "ALT", "laeuft_ab": int(time.time()) + 60, "refresh": "R0",
                                           "refresh_ab": int(time.time()) + 999})
    monkeypatch.setattr(tiktok, "_VERSUCHT", {"zuletzt": 0.0})
    assert tiktok.erneuern_wenn_noetig() is True and tiktok.zugang()["token"] == "TT1"
    assert tiktok.erneuern_wenn_noetig() is False                    # frisch: nichts zu tun


# ---------------------------------------------------------------- LinkedIn (persoenliches Profil)
import linkedin


class FakeLinkedIn:
    """Simuliert OAuth, userinfo, Images/Videos/Posts API; alles andere geht an `weiter` (z. B. FakeMeta)."""
    def __init__(self, weiter=None):
        self.aufrufe = []
        self.weiter = weiter
        self.n = 0
        self.alte_version = None          # diese LinkedIn-Version "gibt es nicht"
        self.posts_fehler = 0             # so oft schlaegt /rest/posts fehl
        self.scope = "openid,profile,w_member_social"

    @staticmethod
    def _r(d, code=200, headers=None):
        text = json.dumps(d) if d is not None else ""
        return SimpleNamespace(status_code=code, json=lambda: d, text=text, content=text.encode(), headers=headers or {})

    def post(self, url, data=None, json=None, headers=None, timeout=None, files=None, params=None):
        if "linkedin.com" not in url:
            return self.weiter.post(url, data=data, files=files, headers=headers, timeout=timeout)
        self.aufrufe.append(("POST", url, data or json, headers))
        if url.endswith("/oauth/v2/accessToken"):
            return self._r({"access_token": "LI1", "expires_in": 5184000, "scope": self.scope})
        return self._r({"message": "unbekannt"}, 404)

    def get(self, url, params=None, headers=None, timeout=None):
        if "linkedin.com" not in url:
            return self.weiter.get(url, params=params, timeout=timeout)
        self.aufrufe.append(("GET", url, params, headers))
        if url.endswith("/v2/userinfo"):
            return self._r({"sub": "abc123", "name": "Attila K."})
        return self._r({"message": "unbekannt"}, 404)

    def put(self, url, data=None, headers=None, timeout=None):
        self.aufrufe.append(("PUT", url, {"bytes": len(data or b"")}, headers))
        return self._r(None, 201, {"etag": f"/etag{len(self.aufrufe)}"})

    def request(self, methode, url, headers=None, json=None, timeout=None, params=None):
        self.aufrufe.append((methode, url, json, headers))
        if headers.get("LinkedIn-Version") == self.alte_version:
            return self._r({"status": 426, "code": "NONEXISTENT_VERSION", "message": "Requested version is not active"}, 426)
        assert headers["X-Restli-Protocol-Version"] == "2.0.0" and headers["Authorization"] == "Bearer LI1"
        if url.endswith("/rest/images?action=initializeUpload"):
            self.n += 1
            return self._r({"value": {"uploadUrl": f"https://www.linkedin.com/dms-uploads/img{self.n}",
                                      "image": f"urn:li:image:I{self.n}"}})
        if url.endswith("/rest/videos?action=initializeUpload"):
            g = json["initializeUploadRequest"]["fileSizeBytes"]
            return self._r({"value": {"video": "urn:li:video:V1", "uploadToken": "",
                                      "uploadInstructions": [{"uploadUrl": "https://www.linkedin.com/up/v1", "firstByte": 0,
                                                              "lastByte": g - 1}]}})
        if url.endswith("/rest/videos?action=finalizeUpload"):
            return self._r(None)
        if "/rest/videos/urn" in url:
            return self._r({"status": "AVAILABLE"})
        if url.endswith("/rest/posts"):
            if self.posts_fehler:
                self.posts_fehler -= 1
                return self._r({"message": "Internal error"}, 500)
            return self._r(None, 201, {"x-restli-id": f"urn:li:share:{700 + len(self.aufrufe)}"})
        return self._r({"message": "unbekannt " + url}, 404)


@pytest.fixture
def fake_li(fake_meta, monkeypatch):
    f = FakeLinkedIn(fake_meta)
    for name in ("post", "get", "put", "request"):
        monkeypatch.setattr(linkedin.requests, name, getattr(f, name))
    monkeypatch.setattr(linkedin, "_VERSION", {"gut": None})
    monkeypatch.setattr(posten, "frage_json", lambda *a, **k: {"text": (
        "The Moon in Scorpio asks for honest conversations this week.\n\nWhen emotions run deeper, clarity helps "
        "more than speed. Take ten minutes today for the talk you keep postponing (it is worth it).")})
    return f


def _li_verbinden(f):
    r = client.get("/linkedin/verbinden", headers=AUTH, follow_redirects=False)
    assert r.status_code == 302
    q = _pq(_up(r.headers["location"]).query)
    return client.get(f"/linkedin/rueckruf?code=abc&state={q['state'][0]}", headers=AUTH, follow_redirects=False), q


def test_linkedin_verbinden_und_ablauf(fake_li, monkeypatch):
    assert client.get("/linkedin/verbinden", headers=AUTH, follow_redirects=False).status_code == 409   # ohne App
    v = client.get("/posten", headers=AUTH).json()
    assert v["verbindungen"]["linkedin"]["eingerichtet"] is False and v["einstellungen"]["plattformen"]["linkedin"] is False
    monkeypatch.setenv("LINKEDIN_CLIENT_ID", "li-id"); monkeypatch.setenv("LINKEDIN_CLIENT_SECRET", "li-geheim")
    r, q = _li_verbinden(fake_li)
    assert q["scope"] == ["openid profile w_member_social"]
    assert q["redirect_uri"] == ["https://agent.example.app/linkedin/rueckruf"]
    assert r.headers["location"] == "/?verbunden=linkedin#posten"
    v = client.get("/posten", headers=AUTH)
    li = v.json()["verbindungen"]["linkedin"]
    assert li["verbunden"] and li["name"] == "Attila K." and not li["bald_ablaufend"] and "LI1" not in v.text
    assert linkedin.zugang()["autor"] == "urn:li:person:abc123"
    # 7 Tage vor Ablauf: Warnung; danach abgelaufen (nicht mehr "verbunden", keine Termine mehr)
    z = linkedin.zugang(); z["laeuft_ab"] = int(time.time()) + 5 * 86400; db.setze_einstellung("linkedin_zugang", z)
    assert linkedin.verbindung()["bald_ablaufend"] is True
    z["laeuft_ab"] = int(time.time()) - 10; db.setze_einstellung("linkedin_zugang", z)
    assert linkedin.verbindung()["abgelaufen"] is True and linkedin.verbindung()["verbunden"] is False
    with pytest.raises(linkedin.LinkedInFehler, match="neu verbinden"):
        linkedin.poste("post", "Hallo", bild=b"jpg")
    # ohne "Share on LinkedIn": klare Meldung
    fake_li.scope = "openid,profile"
    r, _ = _li_verbinden(fake_li)
    assert "Share+on+LinkedIn" in r.headers["location"] or "Share%20on%20LinkedIn" in r.headers["location"]
    assert client.post("/linkedin/trennen", headers=AUTH).status_code == 200
    assert client.get("/posten", headers=AUTH).json()["verbindungen"]["linkedin"]["verbunden"] is False


def test_linkedin_posten_bild_karussell_reel(fake_li, monkeypatch, frische_db):
    monkeypatch.setenv("LINKEDIN_CLIENT_ID", "li-id"); monkeypatch.setenv("LINKEDIN_CLIENT_SECRET", "li-geheim")
    _li_verbinden(fake_li)
    fake_li.alte_version = linkedin.versionen()[0]          # erste Version "gibt es nicht" -> naechste
    tagesplan.erstelle("en")
    heute = {p["art"]: p for p in db.lade_posts(von=HEUTE, bis=HEUTE) if p["sprache"] == "en"}
    # Story: nicht auf LinkedIn
    assert client.post("/posten/jetzt", json={"post_id": heute["story"]["id"], "plattform": "linkedin"}, headers=AUTH).status_code == 400
    # Feed-Post (Karussell) -> Mehrbild-Beitrag
    r = client.post("/posten/jetzt", json={"post_id": heute["post"]["id"], "plattform": "linkedin"}, headers=AUTH)
    assert r.status_code == 200, r.text
    assert r.json()["ergebnis"]["url"].startswith("https://www.linkedin.com/feed/update/urn:li:share:")
    post = [a for a in fake_li.aufrufe if a[1].endswith("/rest/posts")][-1]
    assert post[3]["LinkedIn-Version"] == linkedin.versionen()[1]
    body = post[2]
    assert body["author"] == "urn:li:person:abc123" and body["visibility"] == "PUBLIC" and body["lifecycleState"] == "PUBLISHED"
    n = paket.medien.anzahl_bilder(heute["post"])
    if n > 1:
        assert len(body["content"]["multiImage"]["images"]) == n
    else:
        assert body["content"]["media"]["id"].startswith("urn:li:image:")
    puts = [a for a in fake_li.aufrufe if a[0] == "PUT"]
    assert puts and puts[0][3]["Authorization"] == "Bearer LI1"
    # Text: sachlich umgeschrieben, Link klickbar mit Kennung und Sprache, hoechstens 3 Hashtags, geschuetzte Zeichen
    t = body["commentary"]
    assert t.startswith("The Moon in Scorpio") and "\\(it is worth it\\)" in t
    assert f"https://www.sorayaluxuryastroguide.com/?q=p{heute['post']['id']}&lang=en" in t
    assert t.count("{hashtag|\\#|") == 3 and "bio" not in t.lower()
    assert db.lade_post(heute["post"]["id"])["meta"]["linkedin_text"].startswith("The Moon")   # gemerkt
    # Reel -> Video (Upload in Teilen, Abschluss, warten bis verarbeitet)
    r = client.post("/posten/jetzt", json={"post_id": heute["reel"]["id"], "plattform": "linkedin"}, headers=AUTH)
    assert r.status_code == 200, r.text
    fin = next(a for a in fake_li.aufrufe if a[1].endswith("finalizeUpload"))
    assert fin[2]["finalizeUploadRequest"]["uploadedPartIds"] and fin[2]["finalizeUploadRequest"]["video"] == "urn:li:video:V1"
    body = [a for a in fake_li.aufrufe if a[1].endswith("/rest/posts")][-1][2]
    assert body["content"]["media"]["id"] == "urn:li:video:V1"


def test_linkedin_im_zeitplan_mit_wiederholung(fake_li, monkeypatch, frische_db):
    monkeypatch.setenv("LINKEDIN_CLIENT_ID", "li-id"); monkeypatch.setenv("LINKEDIN_CLIENT_SECRET", "li-geheim")
    monkeypatch.setenv("LINKEDIN_KI", "0")                  # ohne KI: nur aufgeraeumt
    _li_verbinden(fake_li)
    tagesplan.erstelle("en")
    posten.speichere_einstellungen({"an": True, "plattformen": {"facebook": False, "instagram": False}})
    posten.durchlauf(_um(8))
    assert not [t for t in db.lade_veroeffentlichungen(_um(0), _um(23)) if t["plattform"] == "linkedin"]   # Standard aus
    posten.speichere_einstellungen({"plattformen": {"linkedin": True}})
    posten.durchlauf(_um(8))
    li = [t for t in db.lade_veroeffentlichungen(_um(0), _um(23)) if t["plattform"] == "linkedin"]
    assert sorted(t["art"] for t in li) == ["post", "reel"]                      # keine Story
    fake_li.posts_fehler = 1
    r = posten.durchlauf(_um(12, 31))
    assert r["ausgefuehrt"][0]["status"] == "fehler" and "Internal error" in r["ausgefuehrt"][0]["fehler"]
    # nach 15 Minuten der zweite Versuch
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        c.execute("update soraya_veroeffentlichungen set aktualisiert = now() - interval '20 minutes' where plattform = 'linkedin'")
    r = posten.durchlauf(_um(12, 50))
    assert [x["status"] for x in r["ausgefuehrt"]] == ["fertig"]
    feed = next(t for t in db.lade_veroeffentlichungen(_um(0), _um(23)) if t["plattform"] == "linkedin" and t["art"] == "post")
    assert feed["status"] == "fertig" and feed["versuche"] == 2 and feed["extern_id"].startswith("urn:li:share:")
    text = [a for a in fake_li.aufrufe if a[1].endswith("/rest/posts")][-1][2]["commentary"]
    assert "✨" not in text and "?q=p" in text
    posten.speichere_einstellungen({"an": False})


def test_linkedin_text_und_versionen():
    assert linkedin.little_text("Hallo (Test) #astro #3 a_b https://x.com/?q=p1&lang=en") == \
        "Hallo \\(Test\\) {hashtag|\\#|astro} \\#3 a\\_b https://x.com/?q=p1&lang=en"
    assert linkedin.versionen(date(2026, 1, 15)) == ["202511", "202510", "202509", "202508"]
    p = {"id": 5, "sprache": "de", "art": "post", "meta": {"linkedin_text": "Sachlich."}, "text": "x", "hashtags": "#a #b #c #d"}
    assert posten.text_fuer(p, "linkedin") == ("Sachlich.\n\nDein persönliches Horoskop, kostenlos: "
                                              "https://www.sorayaluxuryastroguide.com/?q=p5&lang=de\n\n#a #soraya #b")
    assert posten._li_regelbasiert("Der Mond ✨ wächst.\n\nDein Horoskop: Link in Bio 🔮", "de") == "Der Mond wächst.\n\nDein Horoskop: Link unten"


# ---------------------------------------------------------------- Mehr Wirkung: zweites Reel, Kommentar-Frage, Storys
def _vier_eintraege(sprache="en"):
    d = tagesplan_antwort(sprache)
    d["posts"].append({"art": "reel", "platform": "tiktok", "titel": "Quick sign check", "untertitel": "U",
                       "text": "Scorpio, Cancer, Pisces: today hits different.", "hashtags": TAGS[:4], "bild_punkte": [],
                       "folien": [],
                       "skript": {"hook": "Scorpio, Cancer, Pisces: it hits first", "szenen": ["S1", "S2"],
                                  "einblendungen": ["Scorpio: says it out loud", "Cancer: calls home",
                                                    "Pisces: finally rests"],
                                  "schluss": "Which one are you?"},
                       "fb_beschreibung": "Scorpio, Cancer, Pisces: it hits first. #soraya #astrology #horoscope",
                       "musik_tipp": "dreamy ambient"})
    return d


def test_zweites_reel_tagesplan_und_posten(monkeypatch, frische_db):
    aufrufe = []
    monkeypatch.setattr(tagesplan, "frage_json", lambda s, f, sch, **k: aufrufe.append(1) or _vier_eintraege("en"))
    assert tagesplan.erstelle("en")["posts"] == 4 and len(aufrufe) == 1        # beide Reels aus EINEM Aufruf
    assert "genau vier Einträge" in tagesplan.SYSTEM_PROMPT and "ZWEITES Reel" in tagesplan.SYSTEM_PROMPT
    posts = [p for p in db.lade_posts(von=HEUTE, bis=HEUTE) if p["sprache"] == "en"]
    reels = sorted((p for p in posts if p["art"] == "reel"), key=lambda p: p["id"])
    assert len(reels) == 2 and "reel_nr" not in reels[0]["meta"] and reels[1]["meta"]["reel_nr"] == 2
    assert [posten.platz(p) for p in reels] == ["reel", "reel2"]
    # das Model hat beim zweiten Reel die Kommentar-Frage vergessen -> der Agent ergaenzt genau eine
    assert reels[1]["text"].count("\n\n") == 1 and redaktion.hat_kommentar_frage(reels[1]["text"])
    assert reels[1]["meta"]["pruefung"] == []
    # Posten: eigene Uhrzeit fuers zweite Reel, LinkedIn nur das erste, TikTok beide
    monkeypatch.setattr(posten, "_aktive_plattformen", lambda e: ["facebook", "tiktok", "linkedin"])
    e = posten.speichere_einstellungen({"sprache": "en", "zeiten": {"story": "06:00", "post": "18:00", "reel": "09:00"}})
    assert e["zeiten"] == {"story": "06:00", "post": "18:00", "reel": "09:00", "reel2": "19:30"}
    posten.planen(e, _um(5))
    t = [x for x in db.lade_veroeffentlichungen(_um(0), _um(23, 59)) if x["post_id"] in (reels[0]["id"], reels[1]["id"])]
    erstes = {(x["plattform"], x["geplant_um"].astimezone(himmel.WIEN).strftime("%H:%M")) for x in t if x["post_id"] == reels[0]["id"]}
    zweites = {(x["plattform"], x["geplant_um"].astimezone(himmel.WIEN).strftime("%H:%M")) for x in t if x["post_id"] == reels[1]["id"]}
    assert erstes == {("facebook", "09:00"), ("tiktok", "09:00"), ("linkedin", "09:00")}
    assert zweites == {("tiktok", "19:30"), ("facebook", "19:30")}  # das 2. Reel auf TikTok und Facebook
    assert {x["reel_nr"] for x in t if x["post_id"] == reels[1]["id"]} == {2}
    assert posten.speichere_einstellungen({"zeiten": {"reel2": "20:45"}})["zeiten"]["reel2"] == "20:45"
    # Wochenpaket: zwei Reels, zwei verschiedene Dateinamen
    assert main._dateiname(reels[1], "mp4").startswith(f"soraya-{HEUTE}-reel2-en")
    posten.speichere_einstellungen({"zeiten": {"story": "09:00", "post": "12:30", "reel": "19:00", "reel2": "19:30"}})
    # "Lade ich selbst hoch": Reels auf Facebook gehen nicht mehr automatisch raus, TikTok bleibt
    e = posten.speichere_einstellungen({"selbst": {"facebook": ["reel", "reel2", "quatsch"], "mars": ["post"]}})
    assert e["selbst"] == {"facebook": ["reel", "reel2"]} and posten.einstellungen()["selbst"] == e["selbst"]
    t = {(x["post_id"], x["plattform"]): x for x in db.lade_veroeffentlichungen(_um(0), _um(23, 59))}
    assert t[(reels[0]["id"], "facebook")]["status"] == "abgebrochen" and t[(reels[0]["id"], "tiktok")]["status"] == "geplant"
    assert "selbst" in t[(reels[1]["id"], "facebook")]["fehler"]
    # einzelner Termin: nur TikTok stoppen, dann wieder einplanen
    zid = t[(reels[0]["id"], "tiktok")]["id"]
    assert posten.termin_stoppen(zid)["status"] == "abgebrochen"
    posten.planen(e, _um(5))                                        # bleibt gestoppt (kein neuer Termin)
    assert {x["status"] for x in db.lade_veroeffentlichungen(_um(0), _um(23, 59)) if x["id"] == zid} == {"abgebrochen"}
    assert posten.termin_stoppen(zid, False)["status"] == "geplant"
    import pytest as _pt
    with _pt.raises(KeyError):
        posten.termin_stoppen(999999)
    r = main.posten_termin(zid, main.TerminStopp(stopp=True))
    assert r["status"] == "abgebrochen"
    posten.speichere_einstellungen({"selbst": {}})


def test_kommentar_frage_vier_sprachen():
    for s in ("de", "en", "hu", "it"):
        assert len(redaktion.KOMMENTAR_FRAGEN[s]) >= 5
        for f in redaktion.KOMMENTAR_FRAGEN[s]:
            assert redaktion.hat_kommentar_frage("Hook zuerst. " + f), f          # jede Frage wird wiedererkannt
            if s != "de":
                assert not redaktion._DEUTSCH_IN_FREMD.search(f), f
    text = "Your Moon is loud today.\n\nSay the thing softly.\n\nFind your Moon sign free – link in bio ✨"
    neu = redaktion.mit_kommentar_frage(text, "en", "x")
    absaetze = neu.split("\n\n")
    assert len(absaetze) == 4 and absaetze[-1].startswith("Find your Moon sign") and absaetze[2] in redaktion.KOMMENTAR_FRAGEN["en"]
    assert redaktion.mit_kommentar_frage(neu, "en", "y") == neu                    # nie doppelt
    # Aufforderung im selben Absatz wie der Text
    neu = redaktion.mit_kommentar_frage("Mond im Skorpion. Sag es ruhig. Dein Mondzeichen gratis: Link in Bio", "de", "a")
    assert neu.split("\n\n")[-1] == "Dein Mondzeichen gratis: Link in Bio" and neu.count("\n\n") == 2
    # schon eine Frage am Ende -> nichts anhaengen; Hook-Frage allein zaehlt nicht
    assert redaktion.mit_kommentar_frage("Hook. Welches Zeichen bist du?", "de") == "Hook. Welches Zeichen bist du?"
    assert redaktion.mit_kommentar_frage("Bist du müde?", "de", "z") != "Bist du müde?"
    # Mitmachen mit A/B/C im Bild: nach dem Buchstaben fragen
    assert redaktion.kommentar_frage("hu", antworten=3) == "Neked melyik áll közelebb – A, B vagy C?"   # v2: kein Kommando
    assert redaktion.kommentar_frage("it", antworten=2).endswith("A o B?")
    # Qualitaetspruefung: Hinweis, kein schwerer Befund
    b = redaktion.pruefe_post({"art": "reel", "titel": "T", "text": "Only one line here.", "hashtags": TAGS,
                               "skript": {"hook": "H", "einblendungen": ["a", "b"]}}, "en")
    assert any(x.startswith("Frage zum Kommentieren fehlt") for x in b) and not redaktion.schwer(b)
    assert not any("Kommentieren" in x for x in redaktion.pruefe_post({"art": "story", "titel": "T", "text": "Kurz und gut, oder?"}, "de"))


def test_kommentar_frage_beim_posten(monkeypatch):
    monkeypatch.setattr(posten, "_instagram_name", lambda: "soraya.astroguide")
    p = {"id": 7, "art": "post", "sprache": "it", "hashtags": "#astrologia #luna #oroscopo",
         "text": "La Luna è in Scorpione.\n\nDi' la verità con calma.\n\nIl tuo oroscopo gratis: link in bio",
         "meta": {"thema": "Mitmachen", "bild_punkte": ["Sì", "No", "Forse"]}}
    ig = posten.text_fuer(p, "instagram")
    teile = ig.split("\n\n")
    # Hook, Text, die Frage, Speichern, Hashtags -- ohne Link-Hinweis
    assert teile[0].startswith("La Luna è in Scorpione.") and "link in bio" not in ig.lower() and "@soraya" not in ig
    # nur noch Hook + Frage (+ Speichern), hoechstens 200 Zeichen ohne Hashtags
    assert teile[1].rstrip(" 👇") == "Quale ti somiglia di più – A, B o C?" and teile[2].startswith("🔖 Salvalo per dopo")
    assert len("\n\n".join(teile[:-1])) <= 200
    assert teile[-1] == "#scorpione #soraya #astrologia #luna #oroscopo"     # Sternzeichen zuerst + Such-Hashtags
    fb = posten.text_fuer(p, "facebook")
    assert fb.count("Quale ti somiglia") == 1 and "http" not in fb and "link in cima" not in fb
    assert "link in bio" not in fb.lower() and "qui sotto" not in fb and fb.split("\n\n")[0].startswith("La Luna è in Scorpione.")
    story = {**p, "art": "story", "text": "Come dormi? Rispondi con 🌙", "meta": {}}
    assert "commenti" not in posten.text_fuer(story, "instagram")
    reel = {"id": 8, "art": "reel", "sprache": "de", "text": "Zwei Nächte bis Vollmond.", "hashtags": "#a #b #c"}
    t = posten.text_fuer(reel, "tiktok")
    assert t.split("\n\n")[1].rstrip(" 👇") in [q.rstrip(" 👇") for q in redaktion.KOMMENTAR_FRAGEN["de"]] and t.split("\n\n")[-1].startswith("#a #soraya #b #c")
    assert len(t.rsplit("\n\n", 1)[0]) <= 200


def test_storys_messen_solange_sie_leben(fake_meta, frische_db):
    _verbinde("instagram")
    tagesplan.erstelle("en")
    story = next(p for p in db.lade_posts(von=HEUTE, bis=HEUTE) if p["sprache"] == "en" and p["art"] == "story")
    assert client.post("/posten/jetzt", json={"post_id": story["id"], "plattform": "instagram"}, headers=AUTH).status_code == 200
    jetzt = datetime.now(himmel.WIEN)
    # vor 2 Stunden: noch nicht faellig; nicht gemessen -> zaehlt nicht als 0
    assert posten.miss_storys(jetzt + timedelta(minutes=30)) == 0
    lern = {x["id"]: x for x in db.lade_lern_posts(jetzt - timedelta(days=1))}
    assert lern[story["id"]]["gemessen"] is False
    b = redaktion.bewerte(lambda i: None, statistik={})
    assert redaktion.nicht_gemessen(b) == {"story": 1} and redaktion.erkenntnisse(b, min_posts=1)["arten"] == []
    # nach gut 2 Stunden: gemessen (Reichweite 840 -> 8 Punkte, 1 Antwort -> 3, 3x geteilt -> 12)
    vorher = len(fake_meta.aufrufe)
    assert posten.miss_storys(jetzt + timedelta(hours=2, minutes=5)) == 1
    assert any(a[1].endswith("/insights") for a in fake_meta.aufrufe[vorher:])
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:     # so tun, als waere die Messung um 2 h gewesen
        c.execute("update soraya_veroeffentlichungen set zahlen_am = aktualisiert + interval '2 hours 5 minutes' "
                  "where post_id = %s", (story["id"],))
    assert posten.miss_storys(jetzt + timedelta(hours=3)) == 0                    # zweimal nicht
    assert posten.miss_storys(jetzt + timedelta(hours=20, minutes=5)) == 1          # zweite Messung kurz vor Ablauf
    assert posten.miss_storys(jetzt + timedelta(hours=25)) == 0                     # abgelaufen: nicht mehr fragen
    lern = {x["id"]: x for x in db.lade_lern_posts(jetzt - timedelta(days=1))}
    assert lern[story["id"]]["gemessen"] is True and lern[story["id"]]["kommentare"] == 1
    e = {x["post"]["id"]: x for x in redaktion.bewerte(lambda i: None, statistik={})}[story["id"]]
    assert e["punkte"] == 840 // 100 + 1 * 3 + 3 * 4 and redaktion.erkenntnisse([e], min_posts=1)["arten"][0]["name"] == "story"


def test_erkenntnis_text_mit_heutigem_format():
    erk = {"formate": [{"name": "Mitmachen", "posts": 3, "schnitt": 5.0}, {"name": "Ritual", "posts": 3, "schnitt": 4.0},
                       {"name": "Astro-Wissen", "posts": 2, "schnitt": 3.0},
                       {"name": "Sternzeichen im Fokus", "posts": 3, "schnitt": 2.0}]}
    t = redaktion.erkenntnis_text(erk, "Mitmachen")
    assert "Heute ist Mitmachen dran" in t and "Schwächer" not in t
    t = redaktion.erkenntnis_text(erk, "Deine Woche")
    assert "Sternzeichen im Fokus" not in t                   # altes Format steht nicht mehr im Wochenplan


def test_tiktok_selbst_hochgeladen_ueber_titel():
    import tiktok
    reels = [{"post_id": 7, "titel": "Scorpio Season: 3 Changes"}, {"post_id": 8, "titel": "Kurz"}]
    liste = [{"id": "v1", "title": "Scorpio Season: 3 Changes Scorpio season just started, and i…", "create_time": 1792780000,
              "share_url": "https://tiktok/v1", "view_count": 90, "like_count": 1, "comment_count": 0, "share_count": 0},
             {"id": "v2", "title": "", "create_time": 1792700000, "view_count": 247}]
    z = tiktok.zuordnen_nach_titel(reels, liste)
    assert len(z) == 1 and z[0]["post_id"] == 7 and z[0]["aufrufe"] == 90 and z[0]["reaktionen"] == 1
    # in der App gepostet: Text nur in video_description
    z2 = tiktok.zuordnen_nach_titel(reels, [{"id": "v3", "title": "", "video_description": "Scorpio Season: 3 Changes ✨ #astro",
                                             "view_count": 5}])
    assert len(z2) == 1 and z2[0]["post_id"] == 7 and z2[0]["aufrufe"] == 5
    # zu kurze Titel werden nicht geraten
    assert tiktok.zuordnen_nach_titel([{"post_id": 8, "titel": "Kurz"}], [{"id": "x", "title": "Kurz und gut"}]) == []


def test_tiktok_konto_nur_mit_stats_recht(monkeypatch):
    import tiktok
    monkeypatch.setattr(tiktok, "zugang", lambda: {"token": "t", "rechte": ["user.info.basic"]})
    assert tiktok.konto() is None
    monkeypatch.setattr(tiktok, "zugang", lambda: {"token": "t", "rechte": ["user.info.basic", "user.info.stats"]})
    monkeypatch.setattr(tiktok, "gueltiger_token", lambda: "t")
    monkeypatch.setattr(tiktok, "_get_mit", lambda tok, pfad, **kw: {"data": {"user": {"follower_count": 12, "likes_count": 3, "video_count": 2}}})
    assert tiktok.konto() == {"follower": 12, "likes": 3, "videos": 2}


# ---------------------------------------------------------------- Zahlen-Cockpit (Wirkung)
import cockpit


def _gepostet(titel, art, tag, zahlen, thema="Ritual", stil="frage"):
    """Post mit Veroeffentlichungen (je Plattform gemerkte Zahlen) am Tag `tag` um 12 Uhr."""
    p = db.speichere_posts([{"art": art, "titel": titel, "text": "x"}], quelle="tagesplan", geplant_fuer=tag,
                           meta={"thema": thema, "hook_stil": stil})[0]
    um = datetime.combine(tag, _time(12), tzinfo=himmel.WIEN)
    for pl, z in zahlen.items():
        zid = db.plane_veroeffentlichung(p["id"], pl, um, zurueckgeben=True)
        db.setze_veroeffentlichung(zid, "fertig", extern_id=f"{pl}{p['id']}", url=f"https://x/{pl}")
        if z is not None:
            db.speichere_zahlen(p["id"], pl, z.get("r", 0), z.get("k", 0), z.get("g", 0), reichweite=z.get("reach"),
                                gespeichert=z.get("s"), aufrufe=z.get("views"))
        with psycopg.connect(os.environ["DATABASE_URL"]) as c:
            c.execute("update soraya_veroeffentlichungen set aktualisiert = %s where id = %s", (um, zid))
    return p["id"]


def _stat_fake(monkeypatch, tage_werte, quellen=None):
    monkeypatch.setenv("AGENT_STATS_TOKEN", "z" * 32)
    gefragt = []

    def fake_get(url, params=None, headers=None, timeout=None):
        gefragt.append(params["tage"])
        tage = [{"datum": (HEUTE - timedelta(days=i)).isoformat(), **tage_werte(i)} for i in range(params["tage"])][::-1]
        return SimpleNamespace(status_code=200, json=lambda: {"ok": True, "data": {"tage": tage, "quellen": quellen or {}}}, text="")
    monkeypatch.setattr(wirkung.requests, "get", fake_get)
    return gefragt


def test_cockpit_kennzahlen_vergleich_top_und_tabelle(monkeypatch, frische_db):
    cockpit.leeren()
    # dieser Zeitraum (7 Tage): 2 Posts, davor: 1 Post
    a = _gepostet("Ritual-Reel", "reel", HEUTE - timedelta(days=1),
                  {"instagram": {"r": 40, "k": 5, "g": 3, "s": 10, "reach": 900, "views": 1500},
                   "tiktok": {"r": 100, "k": 8, "g": 2, "views": 2000}})
    b = _gepostet("Feed", "post", HEUTE - timedelta(days=3), {"facebook": {"r": 10, "k": 1, "g": 0},       # ohne Reichweite
                                                               "instagram": None})                       # noch nicht gemessen
    _gepostet("Alt", "post", HEUTE - timedelta(days=9), {"instagram": {"r": 20, "reach": 1000}})
    _gepostet("Zu alt", "post", HEUTE - timedelta(days=20), {"instagram": {"r": 99, "reach": 9999}})
    gefragt = _stat_fake(monkeypatch, lambda i: {"schnellstart_berechnet": 2, "gratis_tests": 3 if i < 7 else 0,
                                                   "neue_konten": 1 if i < 7 else 0},
                         {f"p{b}": {"schritte": {"besuch": 6}, "konten": 1,
                                    "tage": {(HEUTE - timedelta(days=2)).isoformat(): 5, (HEUTE - timedelta(days=8)).isoformat(): 4}}})
    d = client.get("/wirkung/cockpit?tage=7", headers=AUTH).json()
    assert gefragt == [14] and d["statistik"] == "ok" and d["von"] == (HEUTE - timedelta(days=6)).isoformat()
    k = {x["schluessel"]: x for x in d["kpis"]}
    # Erreicht: Reichweite, sonst Aufrufe (TikTok 2000); Facebook ohne Reichweite = 0
    assert k["erreicht"]["wert"] == 900 + 2000 and k["erreicht"]["vorher"] == 1000 and k["erreicht"]["aenderung"] == 190
    assert k["reaktionen"]["wert"] == (40 + 5 + 3 + 10) + (100 + 8 + 2) + (10 + 1) and k["reaktionen"]["vorher"] == 20
    assert k["besuche"]["wert"] == 5 and k["besuche"]["vorher"] == 4 and k["besuche"]["aenderung"] == 25
    assert k["konten"]["wert"] == 7 and k["konten"]["vorher"] == 0 and k["konten"]["aenderung"] is None   # neutral
    # Tabelle: eine Zeile je Post, Spalten je Plattform; "noch nicht gemessen" bleibt leer statt 0
    zeilen = {z["id"]: z for z in d["beitraege"]}
    assert set(zeilen) == {a, b}
    tt = zeilen[a]["plattformen"]["tiktok"]
    assert {k: tt[k] for k in ("erreicht", "reaktionen", "url", "aufrufe", "gefaellt", "kommentare")} == \
        {"erreicht": 2000, "reaktionen": 110, "url": "https://x/tiktok", "aufrufe": 2000, "gefaellt": 100, "kommentare": 8}
    assert tt["gepostet"].startswith((HEUTE - timedelta(days=1)).isoformat()) and tt["zahlen_am"]
    assert zeilen[b]["plattformen"]["instagram"]["erreicht"] is None and zeilen[b]["plattformen"]["facebook"]["erreicht"] == 0
    assert zeilen[b]["besuche"] == 6 and zeilen[b]["konten"] == 1 and zeilen[b]["punkte"] == 6 * 2 + 15 + 10 + 3
    assert [t["id"] for t in d["top"]] == sorted([a, b], key=lambda i: -zeilen[i]["punkte"])
    # Trichter: Erreicht -> Besuche ist der schwaechste Schritt
    t = d["trichter"]
    assert [s["wert"] for s in t["stufen"]] == [2900, 5, 21, 7] and t["schwach"] == "besuche" and "klicken" in t["hinweis"]
    assert t["stufen"][2]["quote"] == 420.0 and not t["stufen"][2].get("schwach")    # ueber 100 % nie "schwach"
    # Verlauf: Erreicht am Posting-Tag, Besuche je Tag
    v = {x["datum"]: x for x in d["verlauf"]}
    assert len(v) == 7 and v[(HEUTE - timedelta(days=1)).isoformat()]["erreicht"] == 2900
    assert v[(HEUTE - timedelta(days=2)).isoformat()]["besuche"] == 5 and v[(HEUTE - timedelta(days=3)).isoformat()]["posts"] == 1
    # nichts verbunden -> keine Follower-Zeile
    assert d["follower"] == [] and len(d["lernen"]["saetze"]) == 3
    # Auswertung fuer die Unterreiter: Reichweite je Plattform und Tag, ehrlich "zu wenig Daten" bei 2 Posts
    an = d["analyse"]
    pt = {x["datum"]: x for x in an["plattform_tage"]}
    assert pt[(HEUTE - timedelta(days=1)).isoformat()]["instagram"] == 900 and pt[(HEUTE - timedelta(days=1)).isoformat()]["tiktok"] == 2000
    assert an["gemessen"] == 2 and an["erkennt"][-1]["id"] == "duenn" and "zu wenig Daten" in an["erkennt"][-1]["text"]
    assert {z["plattform"] for z in an["plattformen"]["zeilen"]} == {"facebook", "instagram", "tiktok"}
    assert an["plattformen"]["post_link_besuche"] == 6 and d["zeiten"]["reel"] == "19:00"
    assert [s["name"] for s in an["zeiten"]["eingestellt"]] == ["Story", "Feed-Post", "Reel", "2. Reel"]
    assert len(an["stile"]) == len(redaktion.HOOK_NAMEN) and all(x["sicherheit"] == "wenig" for x in an["stile"])
    assert an["sprachen"] == [] and an["trichter_vorher"]["stufen"][0]["wert"] == 1000
    assert zeilen[b]["punkte_teile"][0] == {"name": "Neue Konten", "anzahl": 1, "punkte": 15}
    # zwischengespeichert: kein zweiter Engine-Aufruf
    client.get("/wirkung/cockpit?tage=7", headers=AUTH)
    assert gefragt == [14]
    cockpit.leeren()
    client.get("/wirkung/cockpit?tage=30", headers=AUTH)
    assert gefragt[-1] == 60


def test_tiktok_selbst_gepostet_zaehlt_ueberall(monkeypatch, frische_db):
    """Selbst hochgeladenes Reel (kein TikTok-Termin) bekommt seine Zahlen; eigene Videos ohne Soraya-Post
    zaehlen bei Erreicht, Reaktionen, Reichweite pro Tag und Plattformen mit."""
    import tiktok
    cockpit.leeren()
    monkeypatch.delenv("AGENT_STATS_TOKEN", raising=False)
    tag = HEUTE - timedelta(days=1)
    reel = db.speichere_posts([{"art": "reel", "titel": "Scorpio Season: 3 Changes", "text": "x"}], quelle="tagesplan",
                              geplant_fuer=tag, meta={"thema": "Ritual"})[0]
    um = int(datetime.combine(tag, _time(18), tzinfo=himmel.WIEN).timestamp())
    videos = [{"id": "71", "title": "", "video_description": "Scorpio Season: 3 Changes ✨ #astro", "create_time": um,
               "share_url": "https://tiktok/71", "view_count": 300, "like_count": 9, "comment_count": 2, "share_count": 1},
              {"id": "72", "title": "Mein eigenes Video", "create_time": um + 3600, "view_count": 150, "like_count": 4,
               "comment_count": 0, "share_count": 0}]
    db.setze_einstellung(tiktok.SCHLUESSEL, {"token": "t", "rechte": ["video.list"]})
    monkeypatch.setattr(tiktok, "zahlen_erlaubt", lambda z: True)
    monkeypatch.setattr(tiktok, "videos", lambda n=20: videos)
    monkeypatch.setattr(tiktok, "konto", lambda: None)
    monkeypatch.setattr(tiktok, "verbindung", lambda: {"verbunden": True, "zahlen": True})
    zeilen = posten.zahlen_tiktok(datetime.now(himmel.WIEN) - timedelta(days=14))
    assert [(z["post_id"], z["aufrufe"]) for z in zeilen] == [(reel["id"], 300)]
    # jetzt gibt es einen fertigen TikTok-Eintrag mit Zahlen; ein zweiter Abruf passt ueber die Video-ID
    g = db.lade_gemerkte_zahlen("tiktok", datetime.now(himmel.WIEN) - timedelta(days=14))
    assert len(g) == 1 and g[0]["extern_id"] == "71" and g[0]["aufrufe"] == 300 and g[0]["reaktionen"] == 9
    videos[0]["view_count"] = 420
    assert [z["aufrufe"] for z in posten.zahlen_tiktok(datetime.now(himmel.WIEN) - timedelta(days=14))] == [420]
    assert len(db.lade_gemerkte_zahlen("tiktok", datetime.now(himmel.WIEN) - timedelta(days=14))) == 1
    gemerkt = {v["id"]: v for v in posten.tiktok_videos()}
    assert gemerkt["71"]["post_id"] == reel["id"] and gemerkt["72"]["post_id"] is None and gemerkt["72"]["aufrufe"] == 150
    # Cockpit: Reel (420) + eigenes Video (150)
    d = client.get("/wirkung/cockpit?tage=7", headers=AUTH).json()
    k = {x["schluessel"]: x for x in d["kpis"]}
    assert k["erreicht"]["wert"] == 420 + 150 and k["reaktionen"]["wert"] == (9 + 2 + 1) + 4
    assert d["verbunden"]["tiktok"] is True
    pt = {x["datum"]: x for x in d["analyse"]["plattform_tage"]}
    assert pt[tag.isoformat()]["tiktok"] == 570
    pv = {z["plattform"]: z for z in d["analyse"]["plattformen"]["zeilen"]}
    assert pv["tiktok"]["posts"] == 1 and pv["tiktok"]["videos_extra"] == 1 and pv["tiktok"]["erreicht"] == 570
    assert {x["datum"]: x for x in d["verlauf"]}[tag.isoformat()]["erreicht"] == 570
    assert [z["plattformen"]["tiktok"]["erreicht"] for z in d["beitraege"]] == [420]


def test_facebook_zahlen_ersatzabfrage_und_meldung(monkeypatch, frische_db):
    import meta
    db.setze_einstellung("meta_facebook", {"seite_id": "555", "token": "t", "name": "Soraya"})
    gefragt = []

    def fake_get(url, **params):
        gefragt.append(params.get("fields"))
        if "/x2" in url:
            raise meta.MetaFehler("Meta: (#200) pages_read_engagement fehlt")
        if url.endswith("/f1"):
            raise meta.MetaFehler("Meta: (#100) Tried accessing nonexisting field (likes)")
        if url.endswith("/f1/reactions"):
            return {"summary": {"total_count": 5}}
        if url.endswith("/f1/comments"):
            return {"summary": {"total_count": 4}}
        if url.endswith("/u1") and "comments" in (params.get("fields") or ""):
            raise meta.MetaFehler("Meta: (#10) This endpoint requires the 'pages_read_user_content' permission")
        if url.endswith("/u1"):
            return {"reactions": {"summary": {"total_count": 6}}, "shares": {"count": 2}}
        if url.endswith("/r1") and params.get("fields") == "post_id":
            return {"post_id": "999"}
        if url.endswith("/555_999"):
            return {"reactions": {"summary": {"total_count": 11}}, "comments": {"summary": {"total_count": 0}}}
        if url.endswith("/insights"):
            raise meta.MetaFehler("Meta: (#10) read_insights fehlt")
        if url.endswith("/v1") and "reactions" in params["fields"]:
            raise meta.MetaFehler("Meta: (#100) Tried accessing nonexisting field (reactions) on node type (Video)")
        if "likes" in params["fields"]:
            return {"likes": {"summary": {"total_count": 7}}, "comments": {"summary": {"total_count": 2}}}
        return {"reactions": {"summary": {"total_count": 3}}, "comments": {"summary": {"total_count": 1}}, "shares": {"count": 1}}
    monkeypatch.setattr(meta, "_get", fake_get)
    z = meta.facebook_reaktionen([{"post_id": 1, "extern_id": "v1", "art": "reel"}, {"post_id": 2, "extern_id": "p1", "art": "post"},
                                  {"post_id": 3, "extern_id": "x2", "art": "post"}, {"post_id": 4, "extern_id": "s1", "art": "story"},
                                  {"post_id": 5, "extern_id": "f1", "art": "post"}, {"post_id": 6, "extern_id": "r1", "art": "reel"},
                                  {"post_id": 7, "extern_id": "u1", "art": "post"}])
    assert (z[0]["reaktionen"], z[0]["kommentare"]) == (7, 2) and (z[1]["reaktionen"], z[1]["geteilt"]) == (3, 1)
    assert "pages_read_engagement" in z[2]["fehler"] and z[2]["fehler"].startswith("Feed-Post:")
    assert z[3]["nicht_messbar"] and "fehler" not in z[3]                       # Story: ohne Zahlen, kein Fehler
    assert (z[4]["reaktionen"], z[4]["kommentare"]) == (5, 4)                     # ueber die Kanten
    assert z[5]["reaktionen"] == 11                                              # Reel ueber seinen Seitenbeitrag
    assert (z[6]["reaktionen"], z[6]["kommentare"], z[6]["geteilt"]) == (6, 0, 2)   # ohne Recht fuer Kommentare
    monkeypatch.setattr(posten, "_merke", lambda pl, zeilen: sum("fehler" not in x for x in zeilen))
    assert posten.merke_facebook(z) == 5
    a = posten.abruf_stand()["facebook"]
    assert a["ok"] == 5 and a["fehler"] == 1 and "pages_read_engagement" in a["meldung"]
    cockpit.leeren()
    monkeypatch.delenv("AGENT_STATS_TOKEN", raising=False)
    assert client.get("/wirkung/cockpit?tage=7", headers=AUTH).json()["abruf"]["facebook"]["fehler"] == 1


def test_kein_doppelter_post_nach_fehler(monkeypatch, fake_meta, frische_db):
    """Wiederholung nach Fehler: steht der Beitrag schon auf Instagram, wird er nicht noch einmal gepostet.
    Und ein Termin, den ein anderer Durchlauf schon beansprucht hat, wird uebersprungen."""
    import meta as _meta
    p = db.speichere_posts([{"art": "post", "titel": "T", "text": "Hook eins.\n\nMehr.", "sprache": "en"}],
                           quelle="tagesplan", geplant_fuer=HEUTE)[0]
    zid = db.plane_veroeffentlichung(p["id"], "instagram", datetime.now(himmel.WIEN) - timedelta(minutes=5), zurueckgeben=True)
    zeile = next(x for x in db.faellige_veroeffentlichungen(datetime.now(himmel.WIEN)) if x["id"] == zid)
    assert db.beanspruche_veroeffentlichung(zeile) and not db.beanspruche_veroeffentlichung(zeile)   # nur einmal
    gepostet, echt = [], _meta.schon_gepostet
    monkeypatch.setattr(_meta, "schon_gepostet", lambda pl, text: {"id": "IG9", "url": "https://instagram.com/p/x"})
    monkeypatch.setattr(_meta, "poste_instagram", lambda *a, **k: gepostet.append(a) or {"id": "NEU"})
    r = posten.veroeffentliche({**zeile, "versuche": 1}, db.lade_post(p["id"]))
    assert r["id"] == "IG9" and not gepostet
    monkeypatch.setattr(_meta, "schon_gepostet", lambda pl, text: None)
    assert posten.veroeffentliche({**zeile, "versuche": 1}, db.lade_post(p["id"]))["id"] == "NEU" and gepostet
    # Vergleich des Text-Anfangs (Leerzeichen/Gross-Klein egal), alte Beitraege zaehlen nicht
    jetzt = datetime.now(timezone.utc)
    monkeypatch.setattr(_meta, "zugang", lambda d: {"konto_id": "1", "token": "t", "seite_id": "5"})
    monkeypatch.setattr(_meta, "_get", lambda url, **k: {"data": [
        {"id": "A", "caption": "hook EINS.\n\nMehr.", "timestamp": (jetzt - timedelta(hours=20)).isoformat(), "permalink": "a"},
        {"id": "B", "caption": "Hook  eins.\n\nMehr.", "timestamp": (jetzt - timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%S+0000"), "permalink": "b"}]})
    assert echt("instagram", "Hook eins.\n\nMehr.") == {"id": "B", "url": "b"}
    assert echt("instagram", "Ganz anders") is None


def test_publikum_je_plattform(monkeypatch):
    """Ungarisch nur auf Facebook -> reife Leserinnen (Lebensphasen 40er/50plus) und eigene Ansprache im Auftrag."""
    e = {**posten.STANDARD, "sprache": "en", "sprache_pl": {"facebook": "hu"},
         "plattformen": {"facebook": True, "instagram": True, "tiktok": True, "linkedin": False, "pinterest": False}}
    monkeypatch.setattr(posten, "einstellungen", lambda: e)
    assert tagesplan.publikum_fuer("hu") == ["facebook"] and set(tagesplan.publikum_fuer("en")) == {"instagram", "tiktok"}
    assert tagesplan.nur_facebook(["facebook"]) and not tagesplan.nur_facebook(["facebook", "tiktok"])
    a, b = tagesplan.lebensphasen(HEUTE, reif=True)
    assert {a[0], b[0]} == {"40er", "50plus"}
    t = tagesplan.publikum_text(["facebook"])
    assert "45 und 70" in t and "TikTok" not in t and tagesplan.publikum_text([]) == ""
    assert "LOGISCH" in tagesplan.SYSTEM_PROMPT and "Drei-Zeichen-Check" in tagesplan.SYSTEM_PROMPT


def test_neu_erstellen_behaelt_entwuerfe_bei_fehler(monkeypatch, frische_db):
    """Geht das Neu-Schreiben schief, bleiben die alten Entwuerfe des Tages erhalten (vorher waren sie weg)."""
    tagesplan.erstelle("en")
    vorher = [p["id"] for p in db.lade_posts(von=HEUTE, bis=HEUTE) if p["sprache"] == "en"]
    assert vorher
    monkeypatch.setattr(tagesplan, "frage_json", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("Claude weg")))
    r = tagesplan.erstelle("en", erzwingen=True)
    assert r["status"] == "fehler"
    assert [p["id"] for p in db.lade_posts(von=HEUTE, bis=HEUTE) if p["sprache"] == "en"] == vorher


def test_tageszeit_im_auftrag(monkeypatch):
    e = {**posten.STANDARD, "zeiten": {"story": "05:00", "post": "12:00", "reel": "05:00", "reel2": "21:00"}}
    monkeypatch.setattr(posten, "einstellungen", lambda: e)
    t = tagesplan.zeiten_text()
    assert "erstes Reel 05:00 Uhr (früh am Morgen)" in t and "zweites Reel 21:00 Uhr (am Abend)" in t and "heute Abend" in t
    assert "auf den Tag zurückblicken" in t
    # Sternzeichen erkennen (auch mit ungarischen Endungen, ohne falsche Treffer) und abwechseln
    assert tagesplan.zeichen_im_text("Bika, Mérleg, Rák – ma") == {1, 3, 6}
    assert tagesplan.zeichen_im_text("Mérlegek és Bikának") == {1, 6} and tagesplan.zeichen_im_text("Rákóczi út, kosár") == set()
    monkeypatch.setattr(tagesplan.db, "letzte_texte", lambda s, t=4: [
        {"titel": "Így hat rátok a Vénusz", "text": "Bika, Mérleg, Rák – ma", "skript": {"hook": "x", "einblendungen": ["Skorpió: csend"]}}])
    oft, frei = tagesplan.zeichen_rotation("hu")
    assert set(oft) == {1, 3, 6, 7} and 7 not in frei and len(frei) == 8
    zt = tagesplan.zeichen_text("hu")
    assert "Mérleg" in zt and "NICHT" in zt and "Nyilas" in zt
    assert "40-80 Wörter" in tagesplan.SYSTEM_PROMPT and "(geht abends raus)" not in tagesplan.SYSTEM_PROMPT


def test_facebook_feed_als_reel_an_diashow_tagen(monkeypatch):
    import meta as _meta
    gesendet = []
    monkeypatch.setattr(posten, "als_diashow", lambda p, tag=None: True)
    monkeypatch.setattr(posten.paket, "rendere_diashow", lambda p: b"MP4")
    monkeypatch.setattr(_meta, "poste_facebook", lambda art, text, **k: gesendet.append((art, k)) or {"id": "1"})
    posten.veroeffentliche({"plattform": "facebook"}, {"id": 5, "art": "post", "sprache": "hu", "text": "Hook.", "meta": {}})
    assert gesendet[0][0] == "reel" and gesendet[0][1]["video"] == b"MP4"


def test_reel_texte_bearbeiten(frische_db):
    p = db.speichere_posts([{"art": "reel", "titel": "R", "text": "x", "sprache": "hu",
                             "skript": {"hook": "Alt", "einblendungen": ["Kos: Gyors, de őszinte szerelem"], "szenen": [], "schluss": "s"}}],
                           quelle="tagesplan", geplant_fuer=HEUTE)[0]
    r = client.patch(f"/content/{p['id']}", json={"skript": {**p["skript"], "einblendungen": ["Kos: Hamar lángra lobban, de őszintén szeret"]}},
                     headers=AUTH)
    assert r.status_code == 200
    neu = db.lade_post(p["id"])["skript"]
    assert neu["einblendungen"] == ["Kos: Hamar lángra lobban, de őszintén szeret"] and neu["hook"] == "Alt" and neu["schluss"] == "s"


def test_facebook_ohne_user_content_recht(monkeypatch, frische_db):
    """Live-Modus: alles mit Reaktionen/Kommentaren verlangt pages_read_user_content -> Reaktionen ueber /insights,
    und wenn auch das nicht geht, eine verstaendliche Anleitung statt der englischen Meta-Meldung."""
    import meta
    assert "pages_read_user_content" in meta.FB_SCOPES and "read_insights" in meta.FB_SCOPES
    db.setze_einstellung("meta_facebook", {"seite_id": "555", "token": "t", "name": "Soraya"})
    mit_insights = {"an": True}

    def fake_get(url, **params):
        if url.endswith("/insights"):
            if not mit_insights["an"]:
                raise meta.MetaFehler("Meta: (#200) read_insights fehlt")
            if params.get("metric") == "post_reactions_by_type_total":
                return {"data": [{"values": [{"value": {"like": 4, "love": 2}}]}]}
            return {"data": [{"values": [{"value": 321}]}]}
        raise meta.MetaFehler("Meta: (#10) This endpoint requires the 'pages_read_user_content' permission or the "
                              "'Page Public Content Access' feature.")
    monkeypatch.setattr(meta, "_get", fake_get)
    z = meta.facebook_reaktionen([{"post_id": 1, "extern_id": "p1", "art": "post"}])
    assert z[0]["reaktionen"] == 6 and z[0]["reichweite"] == 321 and "fehler" not in z[0]
    mit_insights["an"] = False
    z = meta.facebook_reaktionen([{"post_id": 1, "extern_id": "p1", "art": "post"}])
    assert "Facebook neu verbinden" in z[0]["fehler"] and "Page Public Content" not in z[0]["fehler"]


def test_tiktok_text_zum_kopieren(frische_db):
    p = db.speichere_posts([{"art": "reel", "titel": "Tomorrow's Moon has a history", "sprache": "en",
                             "text": "The Hunter's Moon rises tomorrow.\n\nIt has guided people for centuries.\n\nLink in bio for your free horoscope.",
                             "hashtags": "#astrology #fullmoon #moon #horoscope #zodiac #extra"}], quelle="tagesplan", geplant_fuer=HEUTE)[0]
    t = posten.text_fuer(p, "tiktok")
    assert t.startswith("Tomorrow's Moon has a history\nThe Hunter's Moon rises tomorrow.")    # Titel vorn (Zuordnung)
    assert t.split("\n\n")[-1].startswith("#astrology #soraya #fullmoon #moon #horoscope #zodiac")
    assert any(q.rstrip(" 👇") in t for q in redaktion.KOMMENTAR_FRAGEN["en"]) and "bio" not in t.lower()       # Kommentar-Frage bleibt dabei
    assert len(t.rsplit("\n\n", 1)[0]) <= 200                                     # hoechstens 200 Zeichen ohne Hashtags
    zid = db.plane_veroeffentlichung(p["id"], "tiktok", datetime.now(himmel.WIEN), zurueckgeben=True)
    db.setze_veroeffentlichung(zid, "fertig", extern_id="pub1")
    d = client.get("/posten/tiktok-texte", headers=AUTH).json()["texte"]
    assert [x["post_id"] for x in d] == [p["id"]] and d[0]["text"] == t and d[0]["zuordnet"] is False


def test_instagram_diashow_an_reel_tagen(monkeypatch):
    post = {"id": 9, "art": "post"}
    assert posten.als_diashow(post, date(2026, 10, 27))          # Dienstag: Reel aus den Folien
    assert not posten.als_diashow(post, date(2026, 10, 26))      # Montag: Karussell
    assert not posten.als_diashow({"id": 9, "art": "reel"}, date(2026, 10, 27))
    gesendet = {}
    monkeypatch.setattr(posten.paket, "rendere_diashow", lambda p: b"mp4")
    monkeypatch.setattr(posten.meta, "poste_instagram", lambda art, text, url, **kw: gesendet.update(art=art, url=url) or {"id": "1"})
    monkeypatch.setattr(posten, "als_diashow", lambda p, tag=None: True)
    monkeypatch.setattr(posten, "text_fuer", lambda p, pl: "Text")
    posten.veroeffentliche({"plattform": "instagram"}, {"id": 9, "art": "post", "titel": "T"})
    assert gesendet["art"] == "reel" and "-diashow-" in gesendet["url"] and gesendet["url"].endswith(".mp4")


def test_pinterest_verbinden_und_pin(monkeypatch, frische_db):
    import pinterest
    monkeypatch.setenv("PINTEREST_APP_ID", "pid"); monkeypatch.setenv("PINTEREST_APP_SECRET", "psec")
    monkeypatch.setenv("PINTEREST_SANDBOX", "1")
    gesendet = []

    def fake_post(url, data=None, json=None, headers=None, timeout=None):
        gesendet.append((url, data or json))
        if url.endswith("/pins") or url.endswith("/boards"):
            assert headers["Authorization"] == "Bearer stok"          # Sandbox nur mit dem Sandbox-Schluessel
        if url.endswith("/oauth/token"):
            assert headers["Authorization"].startswith("Basic ")
            return SimpleNamespace(status_code=200, content=b"1", text="", json=lambda: {
                "access_token": "tok", "refresh_token": "ref", "expires_in": 2592000, "refresh_token_expires_in": 31536000,
                "scope": "boards:read,pins:write"})
        if url.endswith("/boards"):
            return SimpleNamespace(status_code=201, content=b"1", text="", json=lambda: {"id": "B1"})
        if url.endswith("/pins"):
            return SimpleNamespace(status_code=201, content=b"1", text="", json=lambda: {"id": "P9"})
        raise AssertionError(url)

    def fake_get(url, params=None, headers=None, timeout=None):
        if url.endswith("/user_account"):
            return SimpleNamespace(status_code=200, content=b"1", text="", json=lambda: {"username": "soraya_astro", "account_type": "BUSINESS"})
        if url.endswith("/boards"):
            return SimpleNamespace(status_code=200, content=b"1", text="", json=lambda: {"items": []})
        raise AssertionError(url)
    monkeypatch.setattr(pinterest.requests, "post", fake_post)
    monkeypatch.setattr(pinterest.requests, "get", fake_get)
    r = client.get("/pinterest/verbinden", headers=AUTH, follow_redirects=False)
    assert r.headers["location"].startswith("https://www.pinterest.com/oauth/?") and "pins%3Awrite" in r.headers["location"]
    state = _pq(_up(r.headers["location"]).query)["state"][0]
    r = client.get(f"/pinterest/rueckruf?code=abc&state={state}", headers=AUTH, follow_redirects=False)
    assert "verbunden=pinterest" in r.headers["location"]
    v = client.get("/posten", headers=AUTH).json()["verbindungen"]["pinterest"]
    assert v["verbunden"] and v["name"] == "soraya_astro" and v["sandbox"] and v["selbst_verlaengert"]
    assert posten.passt("pinterest", "post") and posten.passt("pinterest", "story") and posten.passt("pinterest", "reel")
    # Pin: Titelbild, Link auf die Zeichen-Seite, Text ohne "Link in Bio"
    post = {"id": 5, "art": "post", "sprache": "hu", "titel": "Skorpió: mélyebb beszélgetések", "untertitel": "U",
            "text": "A Skorpió-szezon őszinteséget kér.\n\nLink a bióban.", "hashtags": "#asztrologia #skorpio", "meta": {}}
    monkeypatch.setattr(posten.paket, "hole_bild", lambda p, f="feed": b"jpg")
    with pytest.raises(Exception, match="Sandbox-Schlüssel"):        # Testmodus ohne eigenen Schluessel
        posten.veroeffentliche({"plattform": "pinterest"}, post)
    assert client.get("/posten", headers=AUTH).json()["verbindungen"]["pinterest"]["sandbox_schluessel"] is False
    monkeypatch.setenv("PINTEREST_SANDBOX_TOKEN", "stok")
    out = posten.veroeffentliche({"plattform": "pinterest"}, post)
    assert out == {"id": "P9", "url": None}
    pin = gesendet[-1][1]
    assert gesendet[-1][0] == "https://api-sandbox.pinterest.com/v5/pins" and pin["board_id"] == "B1"
    assert pin["link"].endswith("/hu/csillagjegyek/skorpio?q=p5&lang=hu") and "bió" not in pin["description"]
    assert pin["media_source"]["source_type"] == "image_base64" and pin["title"].startswith("Skorpió")
    # Post ueber ein Sternzeichen -> Pinnwand des Zeichens (Skorpio = 7)
    assert (pinterest.zugang() or {}).get("pinnwaende_sandbox_zeichen") == {"hu-7": "B1"} and not (pinterest.zugang() or {}).get("pinnwaende")


def test_wunsch_zeiten_und_termine_verschieben(frische_db):
    morgen = HEUTE + timedelta(days=1)
    p = db.speichere_posts([{"art": "reel", "titel": "R2", "text": "x"}], quelle="tagesplan", geplant_fuer=morgen,
                           meta={"reel_nr": 2})[0]
    alt = datetime.combine(morgen, _time(19, 30), tzinfo=himmel.WIEN)
    db.plane_veroeffentlichung(p["id"], "instagram", alt)
    assert posten.wunsch_zeiten_einmal() is True and posten.wunsch_zeiten_einmal() is False     # nur einmal
    assert posten.einstellungen()["zeiten"] == {"story": "05:00", "reel": "05:00", "post": "12:00", "reel2": "21:00"}
    t = db.lade_geplante_termine(datetime.now(himmel.WIEN))
    assert [x["geplant_um"].astimezone(himmel.WIEN).strftime("%H:%M") for x in t] == ["21:00"]   # zweites Reel verschoben


def test_studio_als_app_ohne_anmeldung():
    m = client.get("/manifest.webmanifest")
    assert m.status_code == 200 and m.json()["display"] == "standalone" and m.json()["start_url"] == "/"
    i = client.get("/studio-icon-192.png")
    assert i.status_code == 200 and i.content[:8] == b"\x89PNG\r\n\x1a\n"
    assert "fetch" in client.get("/studio-sw.js").text
    assert client.get("/").status_code == 401                                 # das Studio selbst bleibt geschuetzt
    assert 'rel="manifest"' in client.get("/", headers=AUTH).text


def test_plattformen_verbunden_auch_ohne_zahlen():
    import auswertung
    tage = [HEUTE - timedelta(days=i) for i in range(6, -1, -1)]
    pv = auswertung.plattform_vergleich([], {}, tage, verbunden=["tiktok"])
    assert [(z["plattform"], z["erreicht"], z["anteil_erreicht"]) for z in pv["zeilen"]] == [("tiktok", 0, None)]


def test_cockpit_ohne_statistik_und_ohne_posts(monkeypatch, frische_db):
    cockpit.leeren()
    monkeypatch.delenv("AGENT_STATS_TOKEN", raising=False)
    d = client.get("/wirkung/cockpit?tage=90", headers=AUTH).json()
    assert d["tage"] == 90 and d["statistik"] == "nicht_verbunden"
    k = {x["schluessel"]: x for x in d["kpis"]}
    assert k["erreicht"]["wert"] == 0 and k["erreicht"]["aenderung"] is None and k["besuche"]["wert"] is None
    assert d["top"] == [] and d["beitraege"] == [] and d["trichter"]["schwach"] is None
    assert "zu wenig Daten" in d["trichter"]["hinweis"] and d["lernen"]["duenn"]
    assert d["lernen"]["saetze"][0]["text"].startswith("Noch zu wenig Daten")
    assert client.get("/wirkung/cockpit?tage=5", headers=AUTH).json()["tage"] == 7       # nur 7/30/90


def test_cockpit_follower_nur_verbundene(monkeypatch, frische_db):
    cockpit.leeren()
    monkeypatch.delenv("AGENT_STATS_TOKEN", raising=False)
    db.setze_einstellung("meta_instagram", {"token": "t", "konto_id": "1"})
    posten.merke_follower(100, HEUTE - timedelta(days=7))
    posten.merke_follower(112, HEUTE)
    posten.merke_follower(50, HEUTE, "tiktok_follower")                  # TikTok nicht verbunden -> ausgeblendet
    d = cockpit.cockpit(7)
    assert d["follower"] == [{"plattform": "instagram", "follower": 112, "zuwachs_7": 12, "am": HEUTE.isoformat()}]
    db.setze_einstellung("meta_facebook", {"token": "t", "seite_id": "5"})
    cockpit.leeren()
    assert [f["plattform"] for f in cockpit.cockpit(7)["follower"]] == ["facebook", "instagram"]
    assert cockpit.cockpit(7)["follower"][0]["follower"] is None          # verbunden, noch nie gemessen


def test_gestern_zeile(monkeypatch, frische_db):
    cockpit.leeren()
    monkeypatch.delenv("AGENT_STATS_TOKEN", raising=False)
    db.setze_einstellung("meta_instagram", {"token": "t", "konto_id": "1"})
    posten.merke_follower(100, HEUTE - timedelta(days=2))
    posten.merke_follower(108, HEUTE - timedelta(days=1))
    g = client.get("/wirkung/gestern", headers=AUTH).json()
    assert g["datum"] == (HEUTE - timedelta(days=1)).isoformat()
    assert g["follower"] == 8 and g["aufrufe"] is None and g["konten"] is None     # keine Posts, keine Statistik
    cockpit.leeren()
    db.setze_einstellung("meta_instagram", {})                                     # nicht verbunden -> keine Zahl
    assert cockpit.gestern()["follower"] is None


def test_app_reel_nur_sonntags_und_jede_woche_andere_funktion():
    sonntage = [date(2026, 11, 15) + timedelta(weeks=i) for i in range(4)]
    assert len({tagesplan.app_funktion(t)[0] for t in sonntage}) == 4
    assert all(tagesplan.app_funktion(date(2026, 11, 9) + timedelta(days=i)) is None for i in range(6))
    t = tagesplan.app_reel_text(sonntage[0])
    assert "Drei-Zeichen-Check" in t and "App-Reel" in t and tagesplan.app_reel_text(date(2026, 11, 14)) == ""


def test_freier_tag_ohne_arbeitsthema():
    assert tagesplan._ostersonntag(2026) == date(2026, 4, 5) and tagesplan._ostersonntag(2027) == date(2027, 3, 28)
    assert tagesplan.frei(date(2026, 11, 15)) and tagesplan.frei(date(2026, 12, 25)) and tagesplan.frei(date(2026, 4, 6))
    assert not tagesplan.frei(date(2026, 11, 16))
    for i in range(28):
        t = date(2026, 11, 14) + timedelta(days=i)
        for sp in ("de", "en", "hu", "it"):
            th = tagesplan.lebensthemen(t, sp)
            assert not (tagesplan.frei(t) and any(x.startswith("Arbeit") for x in th))
    assert "freier Tag" in tagesplan.tag_text(date(2026, 11, 15)) and tagesplan.tag_text(date(2026, 11, 17)) == "Heute ist Dienstag."


def test_amtston_wird_erkannt():
    p = {"art": "post", "titel": "Mérleg, 3 dolgot engedélyezek most neked", "text": "Szép nap.", "skript": None}
    assert any("Behörde" in b for b in tagesplan.stil_befunde(p, "hu"))
    ok = {"art": "post", "titel": "Mérleg, 3 dolog, amit most megengedhetsz magadnak", "text": "Szép nap."}
    assert not any("Behörde" in b for b in tagesplan.stil_befunde(ok, "hu"))
    assert any("Behörde" in b for b in tagesplan.stil_befunde({"text": "Today I permit you three things."}, "en"))


def test_reels_nur_freitags_in_de_und_en(monkeypatch):
    monkeypatch.delenv("REELS_WOECHENTLICH", raising=False)
    mo, fr = date(2026, 11, 16), date(2026, 11, 20)
    assert tagesplan.reels_heute("hu", mo) and not tagesplan.reels_heute("de", mo) and not tagesplan.reels_heute("en", mo)
    assert tagesplan.reels_heute("de", fr) and tagesplan.reels_heute("en", fr)
    monkeypatch.setenv("REELS_WOECHENTLICH", "")
    assert tagesplan.reels_heute("de", mo)
    roh = {"posts": [{"art": a, "text": "x", "skript": {"hook": "Kos: szia"} if a == "reel" else {}}
                     for a in ("post", "reel", "story", "reel")]}
    assert [p["art"] for p in tagesplan._aufbereiten(roh, "de", "", reels=False)] == ["post", "story"]
    assert [p["art"] for p in tagesplan._aufbereiten(roh, "de", "")] == ["post", "reel", "story", "reel"]


def test_kommentare_lesen_vorschlagen_erledigen(monkeypatch, frische_db):
    import kommentare
    import claude
    kommentare.leeren()
    monkeypatch.setattr(meta, "zugang", lambda d: {"token": "T", "seite_id": "S1"})
    monkeypatch.setattr(meta, "verbindungen", lambda: {"facebook": {"verbunden": True}})
    monkeypatch.setattr(db, "lade_gepostete", lambda pl, seit, limit=30: [
        {"post_id": 7, "extern_id": "S1_99", "url": "https://fb/99", "titel": "Rák, Bak", "art": "reel", "sprache": "hu"},
        {"post_id": 8, "extern_id": "S1_98", "url": "https://fb/98", "titel": "Story", "art": "story", "sprache": "hu"}])
    abfragen = []

    def get(url, **p):
        abfragen.append(url)
        return {"data": [
            {"id": "c1", "message": "Halak", "created_time": "2026-11-18T08:00:00+0000", "from": {"id": "u1", "name": "Kiss Erika"}},
            {"id": "c2", "message": "Köszönöm!", "created_time": "2026-11-18T09:00:00+0000", "from": {"id": "u2", "name": "Nagy Anna"},
             "comments": {"data": [{"from": {"id": "S1"}}]}},
            {"id": "c3", "message": "Danke an alle", "from": {"id": "S1", "name": "Soraya"}}]}
    monkeypatch.setattr(meta, "_get", get)
    d = client.get("/kommentare", headers=AUTH).json()
    assert d["verbunden"] and d["offen"] == 1 and [k["id"] for k in d["kommentare"]] == ["c1", "c2"]
    assert d["kommentare"][1]["status"] == "erledigt" and len(abfragen) == 1          # Story ohne Kommentare, Seite selbst nicht
    gefragt = []

    def frage(system, frage, schema, **kw):
        gefragt.append(frage)
        return {"antworten": [{"id": "c1", "art": "herz", "hinweis": "Nur ihr Sternzeichen.", "vorschlaege": ["Szép napot, Halak! 🐟", " "]}]}
    monkeypatch.setattr(claude, "frage_json", frage)
    v = client.post("/kommentare/vorschlaege", json={"ids": ["c1"]}, headers=AUTH).json()
    assert v["kommentare"][0]["vorschlag"]["vorschlaege"] == ["Szép napot, Halak! 🐟"] and "Erika" in gefragt[0]
    client.post("/kommentare/vorschlaege", json={"ids": ["c1"]}, headers=AUTH)
    assert len(gefragt) == 1                                                     # gemerkt, kein zweiter Aufruf
    assert client.post("/kommentare/c1/erledigt", headers=AUTH).json()["ok"]
    d = client.get("/kommentare", headers=AUTH).json()
    c1 = next(k for k in d["kommentare"] if k["id"] == "c1")
    assert d["offen"] == 0 and c1["status"] == "erledigt" and c1["vorschlag"]["art"] == "herz"


def test_drei_zeichen_nicht_zwei_tage_hintereinander(frische_db):
    tag = date(2026, 11, 18)
    db.speichere_posts([{"art": "reel", "platform": "tiktok", "titel": "x", "text": "x", "sprache": "hu",
                         "skript": {"hook": "Mérleg, Bika, Halak: ma este"}}], quelle="himmel",
                       geplant_fuer=tag - timedelta(days=1), meta={"reel_nr": 2})
    neu = {"art": "reel", "_reel_nr": 2, "skript": {"hook": "Vízöntő, Bika, Halak: ma este hazatalál a szeretet"}}
    b = tagesplan.wiederholung_befunde(neu, "hu", tag)
    assert b and b[0].startswith(tagesplan.ZEICHEN_WIEDERHOLT) and tagesplan.hart(b)
    ok = {"art": "reel", "_reel_nr": 2, "skript": {"hook": "Kos, Bika, Nyilas: ma bátorság"}}
    assert tagesplan.wiederholung_befunde(ok, "hu", tag) == []                       # nur eins gleich -> erlaubt
    assert tagesplan.wiederholung_befunde({**neu, "_reel_nr": None}, "hu", tag) == []  # erstes Reel: keine Regel
    assert "Bika" in tagesplan.dreier_gestern_text("hu", tag) and tagesplan.dreier_gestern_text("de", tag) == ""


def test_lern_saetze_mehr_weniger_test():
    def e(i, thema, punkte, stil="frage"):
        return {"post": {"id": i, "art": "post", "meta": {"thema": thema, "hook_stil": stil}}, "punkte": punkte, "gemessen": True}
    b = [e(1, "Ritual", 40), e(2, "Ritual", 30), e(3, "Rückblick & Vorschau", 5), e(4, "Rückblick & Vorschau", 7)]
    s = {x["art"]: x["text"] for x in cockpit.lern_saetze(b)["saetze"]}
    assert "„Ritual“" in s["mehr"] and "Ø 35 Punkte" in s["mehr"] and "Rückblick" in s["weniger"] and "Ø 6 Punkte" in s["weniger"]
    # alte Formate (nicht mehr im Wochenplan) zaehlen nicht als "Weniger davon"
    alt = b + [e(5, "Sternzeichen im Fokus", 0), e(6, "Sternzeichen im Fokus", 1)]
    assert "Sternzeichen im Fokus" not in cockpit.lern_saetze(alt)["saetze"][1]["text"]
    assert s["test"].startswith("Anfang „") and "bisher 0 von 3" in s["test"]
    nah = [e(1, "Ritual", 10), e(2, "Ritual", 10), e(3, "Mitmachen", 9), e(4, "Mitmachen", 9.5)]
    assert "Nichts fällt deutlich ab" in cockpit.lern_saetze(nah)["saetze"][1]["text"]
    assert cockpit._komma(4.25) == "4,2" or cockpit._komma(4.25) == "4,3"
    alle = [e(i * 10 + k, "Ritual", 5 + i, st) for i, st in enumerate(redaktion.HOOK_NAMEN) for k in range(3)]
    alle += [{"post": {"id": 900 + i, "art": "post", "meta": {"aufforderung": a}}, "punkte": 1, "gemessen": True}
             for i, a in enumerate(list(redaktion.AUFFORDERUNG_NAMEN) * 3)]
    r = cockpit.lern_saetze(alle)
    assert r["saetze"][2]["text"].startswith("Soraya bleibt meist beim Anfang") and r["test_kurz"].startswith("weiter den Anfang")


def test_wochenbericht_ab_montag_bis_weggeklickt(monkeypatch, frische_db):
    cockpit.leeren()
    montag = HEUTE - timedelta(days=HEUTE.weekday())
    _gepostet("Bester der Woche", "reel", montag - timedelta(days=3), {"instagram": {"r": 50, "reach": 1200}})
    _gepostet("Davor", "post", montag - timedelta(days=10), {"instagram": {"r": 5, "reach": 1000}})
    _stat_fake(monkeypatch, lambda i: {"neue_konten": 1})
    w = client.get("/wirkung/wochenbericht", headers=AUTH).json()
    assert w["zeigen"] and w["von"] == (montag - timedelta(days=7)).isoformat() and w["bis"] == (montag - timedelta(days=1)).isoformat()
    assert w["zahlen"].startswith("1.200 erreicht (+20 %)") and "7 neue Konten" in w["zahlen"]
    assert w["bester"]["titel"] == "Bester der Woche" and w["test"]
    assert client.post("/wirkung/wochenbericht/gesehen", json={"woche": "kaputt"}, headers=AUTH).status_code == 400
    assert client.post("/wirkung/wochenbericht/gesehen", json={"woche": w["woche"]}, headers=AUTH).status_code == 200
    assert client.get("/wirkung/wochenbericht", headers=AUTH).json()["zeigen"] is False
    # naechste Woche: neuer Bericht erscheint wieder (auch wenn es nicht Montag ist)
    w2 = cockpit.wochenbericht(heute=montag + timedelta(days=9))
    assert w2["woche"] != w["woche"]
    monkeypatch.delenv("AGENT_STATS_TOKEN", raising=False)                 # ohne Daten: keine Karte
    assert cockpit.wochenbericht(heute=montag + timedelta(days=70))["zeigen"] is False


import auswertung


def _p(i, platz, stunde, erreicht, punkte, tag=None, sprache="en", fmt="Ritual", stil="frage", pl="instagram"):
    tag = tag or HEUTE - timedelta(days=i % 6)
    return {"id": i, "titel": f"Post {i}", "art": "reel" if platz.startswith("reel") else platz, "platz": platz,
            "stunde": stunde, "tag": tag, "erreicht": erreicht, "punkte": punkte, "gemessen": True, "format": fmt,
            "hook_stil": stil, "aufforderung": "partner", "sprache": sprache, "besuche": 0,
            "plattformen": {pl: {"erreicht": erreicht, "reaktionen": punkte}}}


def _auswerten(posts, kpis=None, trichter=None, zeiten=None, verlaeufe=None):
    tage = [HEUTE - timedelta(days=i) for i in range(29, -1, -1)]
    kpis = kpis or [{"schluessel": "erreicht", "wert": 0, "vorher": None, "aenderung": None}]
    tr = trichter or cockpit.trichter({})
    return auswertung.auswerten(posts, tage=tage, quellen={"bio-tt": {"tage": {HEUTE.isoformat(): 7}}}, kpis=kpis,
                                trichter=tr, trichter_vorher=tr, follower_verlaeufe=verlaeufe or {},
                                zeiten=zeiten or {"story": "09:00", "post": "12:30", "reel": "19:00", "reel2": "19:30"})


def test_auswertung_soraya_erkennt():
    posts = ([_p(i, "reel", 9, 900, 30, pl="tiktok") for i in range(4)] + [_p(10 + i, "reel", 19, 300, 10) for i in range(3)]
             + [_p(20 + i, "post", 12, 200, 5, fmt="Rückblick", sprache="de") for i in range(3)])
    a = _auswerten(posts, kpis=[{"schluessel": "erreicht", "wert": 5000, "vorher": 2500, "aenderung": 100},
                                {"schluessel": "besuche", "wert": 40, "vorher": 20, "aenderung": 100}],
                   trichter=cockpit.trichter({"erreicht": 5000, "besuche": 40, "gratis": 2, "konten": 0}),
                   verlaeufe={"instagram": {(HEUTE - timedelta(days=40)).isoformat(): 1, HEUTE.isoformat(): 4}})
    k = {x["id"]: x for x in a["erkennt"]}
    assert len(a["erkennt"]) <= 5 and [x["gewicht"] for x in a["erkennt"]] == sorted((x["gewicht"] for x in a["erkennt"]), reverse=True)
    assert "duenn" not in k
    assert k["arten"]["text"] == "Reels erreichen 3,2× mehr Menschen als Feed-Posts" and k["arten"]["zahl"] == "3,2×"
    # Reels um 9 besser als um 19 -> Vorschlag zum Übernehmen (nur ausfuellen, nie speichern)
    z = k["zeit-reel"]
    assert z["text"] == "Reels um 9 Uhr laufen besser als um 19 Uhr" and z["aktion"]["zeit"] == "09:00" and z["aktion"]["platz"] == "reel"
    assert k["landing"]["text"].startswith("Besuche steigen, aber kaum Gratis-Tests") and k["landing"]["zahl"] == "5 %"
    assert k["trend"]["zahl"] == "+100 %"
    # weitere Bausteine der Unterreiter
    assert a["plattformen"]["zeilen"][-1]["plattform"] == "tiktok" and a["plattformen"]["zeilen"][-1]["besuche"] == 7
    assert [s["name"] for s in a["sprachen"]] == ["Englisch", "Deutsch"]
    zellen = {(c["tag"], c["slot"]): c for c in a["zeiten"]["zellen"]}
    assert sum(c["posts"] for c in zellen.values()) == 10 and a["zeiten"]["eingestellt"][2]["slot"] == 4
    assert a["formate"][0]["name"] == "Ritual" and a["formate"][0]["sicherheit"] == "gut"
    assert a["follower"][0]["zuwachs"] == 3 and a["follower"][0]["punkte"][0]["davor"]
    stile = {s["schluessel"]: s for s in a["stile"]}
    assert stile["frage"]["posts"] == 10 and stile["zahl"]["posts"] == 0 and stile["zahl"]["sicherheit"] == "wenig"
    # eingestellte Zeit liegt schon im besten Fenster -> kein Übernehmen
    b = _auswerten(posts, zeiten={"reel": "09:30", "post": "12:30"})
    assert {x["id"]: x for x in b["erkennt"]}["zeit-reel"]["aktion"] is None
    # Ausreisser
    c = _auswerten([_p(i, "post", 12, 300, 4) for i in range(6)] + [_p(9, "post", 12, 3000, 40, fmt="Mitmachen")])
    aus = {x["id"]: x for x in c["erkennt"]}["ausreisser"]
    assert aus["post_id"] == 9 and "Format Mitmachen" in aus["text"] and aus["zahl"] == "4,4×"


def test_auswertung_wenig_daten_ehrlich():
    a = _auswerten([_p(1, "story", 9, 12, 0), _p(2, "post", 12, 30, 1)])
    assert [x["id"] for x in a["erkennt"]] == ["duenn"] and a["erkennt"][0]["zahl"] == "2"
    assert all(not g["genug"] for g in a["arten"]) and a["zeiten"]["beste"] == []
    leer = _auswerten([])
    assert leer["erkennt"][0]["detail"].startswith("0 gemessene Posts") and leer["arten"] == [] and leer["formate"] == []


def test_besucher_woher_und_wann():
    from datetime import date
    import cockpit
    assert cockpit.kanal("bio-ig") == cockpit.kanal("ref-ig") == "instagram"
    assert cockpit.kanal("seo-widder") == cockpit.kanal("ref-google") == "google"
    assert cockpit.kanal("p5", {"instagram": {}, "facebook": {}}) == "facebook"
    assert cockpit.kanal("p5", {"instagram": {}}) == "posts"
    assert cockpit.kanal("direkt") == "direkt" and cockpit.kanal("teilen-trio") == "geteilt" and cockpit.kanal("xyz") == "andere"
    tage = [date(2026, 10, 20), date(2026, 10, 21)]
    vor = [date(2026, 10, 18), date(2026, 10, 19)]
    quellen = {"bio-ig": {"tage": {"2026-10-20": 4, "2026-10-21": 6, "2026-10-19": 2}},
               "seo-widder": {"tage": {"2026-10-21": 3}}, "p7": {"tage": {"2026-10-20": 1}}}
    posts = [{"id": 7, "titel": "Vollmond", "plattformen": {"facebook": {}}}]
    b = cockpit.besucher(quellen, posts, tage, vor, {"2026-10-21": {"20": 5, "09": 1}})
    assert b["gesamt"] == 14 and b["vorher"] == 2 and b["aenderung"] is None      # zu wenig davor fuer Prozente
    assert [k["schluessel"] for k in b["kanaele"]] == ["instagram", "google", "facebook"]
    assert b["kanaele"][0]["tage"] == [4, 6] and b["je_tag"] == [5, 9]
    assert b["kanaele"][2]["details"][0]["name"] == "Post: Vollmond"
    assert b["wochentage"][1:3] == [5, 9] and b["beste_stunde"] == 20 and b["stunden"][9] == 1 and b["bester_tag"] == "Mi"
    assert cockpit.besucher({}, [], tage, vor)["stunden"] is None


def test_pinterest_titel_und_text():
    p = {"id": 4, "art": "post", "sprache": "de", "titel": "Vollmond im Stier", "text": "Heute wird es ruhig.\n\nLink in Bio", "hashtags": "#a #b"}
    assert posten.pin_titel(p) == "Vollmond im Stier – Horoskop & Astrologie"
    assert posten.pin_titel({**p, "titel": "Dein Horoskop heute"}) == "Dein Horoskop heute"     # Stichwort schon drin
    t = posten.pinterest_text(p)
    assert "Bio" not in t and t.startswith("Heute wird es ruhig.") and len(t.rsplit("\n\n", 1)[0]) <= 200
    assert "Mondphasen" in t and "#a #b" in t and "#stier" in t and "#horoskop" in t      # Suchwoerter + Sternzeichen
    assert "tippe auf den Pin" in posten.pinterest_text({**p, "titel": "Ruhe", "text": "Ruhig."})   # passt sie, kommt die Aufforderung
    # alle Plattformen: Thema zuerst, Sternzeichen und grosser Such-Hashtag dazu, ohne Doppelte (auch mit Akzenten)
    q = {"id": 5, "art": "reel", "sprache": "hu", "titel": "Skorpió: mélyebb", "text": "x", "meta": {},
         "hashtags": "#skorpioszezon #asztrologia #holdfazis #szerelem #tarot"}
    ig = posten.seo_tags(q, "instagram")
    assert ig[0] == "#skorpió" and "#skorpioszezon" in ig and len(ig) == 5        # Sternzeichen zuerst
    assert len(posten.seo_tags(q, "facebook")) == 5 and len(posten.seo_tags(q, "tiktok")) == 8
    pin = posten.seo_tags(q, "pinterest")
    assert len(pin) == 10 and "#asztrológia" not in pin                       # = #asztrologia
    tt = posten.tiktok_text(q)
    assert len(tt) <= 200 and tt.split("\n\n")[-1].startswith("#skorpió")      # gesamt hoechstens 200 Zeichen
    # Story als Pin: ohne Antwort-Knoepfe
    st = posten.pin_fassung({"art": "story", "text": "Spürst du es? Antworte mit 🌙 oder ☀️", "meta": {"bild_punkte": ["🌙 Ja", "☀️ Nein"]}})
    assert st["meta"]["bild_punkte"] == [] and "Antworte" not in st["text"]
    feed = posten.pin_fassung({"art": "post", "text": "x", "meta": {"folien": [{"titel": "A", "text": "B"}]}})
    assert posten.paket.medien.folien_von(feed) == []          # Feed-Pin ohne „Wischen“


def test_sprache_je_plattform(frische_db):
    e = posten.speichere_einstellungen({"sprache": "en", "sprache_pl": {"facebook": "hu", "instagram": "", "xyz": "hu"}})
    assert e["sprache_pl"] == {"facebook": "hu"}
    assert posten.sprache_fuer(HEUTE, "post", e, "facebook") == "hu" and posten.sprache_fuer(HEUTE, "post", e, "instagram") == "en"
    assert posten.benoetigte_sprachen(e, [HEUTE]) == ["en", "hu"]
    r = client.put("/posten/einstellungen", json={"sprache_pl": {"facebook": "hu"}}, headers=AUTH).json()
    assert r["einstellungen"]["sprache_pl"] == {"facebook": "hu"}            # auch ueber die Schnittstelle
    e2 = posten.speichere_einstellungen({"sprache_pl": {"facebook": ""}})
    assert e2["sprache_pl"] == {} and posten.benoetigte_sprachen(e2, [HEUTE]) == ["en"]
    # Facebook-Text: kein Link im Text, Hinweis auf den Link der Seite und Folgen-Zeile am Ende
    t = posten.text_fuer({"id": 3, "art": "post", "sprache": "hu", "text": "Hook.\n\nMehr Text.", "hashtags": "#a #b", "meta": {}}, "facebook")
    teile = t.split("\n\n")
    assert teile[0].startswith("Hook.") and "http" not in t and not any("oldalunk tetején" in x for x in teile) \
        and any("Kövesd az oldalt" in x for x in teile)


def test_sprachwechsel_entfernt_alte_termine(fake_meta, frische_db):
    _verbinde("facebook")
    _verbinde("instagram")
    posten.speichere_einstellungen({"sprache": "en", "plattformen": {"facebook": True, "instagram": True}})
    tagesplan.erstelle("en")
    tagesplan.erstelle("hu")
    posten.planen(jetzt=datetime.combine(HEUTE, datetime.min.time()).replace(hour=0, minute=1, tzinfo=himmel.WIEN))
    def fb_sprachen():
        with psycopg.connect(os.environ["DATABASE_URL"]) as c:
            return {r[0] for r in c.execute("select p.sprache from soraya_veroeffentlichungen v join soraya_posts p on p.id = v.post_id "
                                            "where v.plattform = 'facebook' and v.status = 'geplant'")}
    assert fb_sprachen() == {"en"}
    posten.speichere_einstellungen({"sprache_pl": {"facebook": "hu"}})
    assert fb_sprachen() == {"hu"}                                        # alte EN-Termine fallen weg, HU entstehen
    ig = posten.einstellungen()
    assert posten.sprache_passt({"art": "post", "sprache": "en", "geplant_fuer": HEUTE}, "instagram", ig)
    assert not posten.sprache_passt({"art": "post", "sprache": "en", "geplant_fuer": HEUTE}, "facebook", ig)


def test_neu_erstellen_postet_nicht_doppelt(fake_meta, frische_db):
    _verbinde("instagram")
    posten.speichere_einstellungen({"sprache": "en", "plattformen": {"facebook": False, "instagram": True}})
    tagesplan.erstelle("en")
    frueh = datetime.combine(HEUTE, datetime.min.time()).replace(hour=0, minute=1, tzinfo=himmel.WIEN)
    posten.planen(jetzt=frueh)
    story = next(p for p in db.lade_posts(von=HEUTE, bis=HEUTE) if p["art"] == "story")
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        c.execute("update soraya_veroeffentlichungen set status = 'fertig' where post_id = %s", (story["id"],))
    db.aendere_post(story["id"], {"status": "gepostet"})        # wie nach dem echten Posten
    tagesplan.erstelle("en", erzwingen=True)                 # "Neu erstellen" nach dem Posten der Story
    # fuer den schon geposteten Platz entsteht gar keine neue Story mehr (keine Dopplung im Plan)
    assert [p["id"] for p in db.lade_posts(von=HEUTE, bis=HEUTE) if p["art"] == "story"] == [story["id"]]


def test_tiktok_nachpruefen_nach_dem_hochladen(fake_meta, monkeypatch, frische_db):
    """Nach dem Hochladen fragt Soraya spaeter noch einmal nach: im Posteingang -> fertig, abgelehnt -> Fehler (ohne Automatik)."""
    import tiktok
    p, p2 = db.speichere_posts([{"art": "reel", "titel": "R", "text": "t"}, {"art": "reel", "titel": "R2", "text": "t"}],
                               quelle="tagesplan", geplant_fuer=date.today())
    jetzt = datetime.now(himmel.WIEN)
    z1 = db.plane_veroeffentlichung(p["id"], "tiktok", jetzt, zurueckgeben=True)
    z2 = db.plane_veroeffentlichung(p2["id"], "tiktok", jetzt, zurueckgeben=True)
    db.setze_veroeffentlichung(z1, "fertig", extern_id="v_inbox_file~1", extern_stand="PROCESSING_UPLOAD")
    db.setze_veroeffentlichung(z2, "fertig", extern_id="v_inbox_file~2")          # aelterer Termin ohne Stand
    gefragt, antworten = [], {"v_inbox_file~2": {"status": "PROCESSING_DOWNLOAD"}}
    monkeypatch.setattr(tiktok, "status", lambda pid: gefragt.append(pid) or antworten[pid])
    assert posten.tiktok_nachpruefen() == 1 and gefragt == ["v_inbox_file~2"]     # frisch hochgeladen: erst nach 5 Min.
    db.setze_veroeffentlichung(z2, "fertig", extern_id="v_inbox_file~2")
    with db._verbindung() as conn, conn.cursor() as cur:
        cur.execute("update soraya_veroeffentlichungen set extern_geprueft = now() - interval '6 minutes' where id = %s;", (z1,))
        conn.commit()
    antworten.update({"v_inbox_file~1": {"status": "SEND_TO_USER_INBOX"},
                      "v_inbox_file~2": {"status": "FAILED", "fail_reason": "video_pull_failed"}})
    gefragt.clear()
    assert posten.tiktok_nachpruefen() == 2
    t = {x["post_id"]: x for x in db.lade_veroeffentlichungen(jetzt - timedelta(days=1), jetzt + timedelta(days=1))}
    assert t[p["id"]]["status"] == "fertig" and t[p["id"]]["extern_stand"] == "SEND_TO_USER_INBOX"
    assert t[p2["id"]]["status"] == "fehler" and "video_pull_failed" in t[p2["id"]]["fehler"]
    # fertige werden nicht mehr gefragt, und nicht oefter als alle 5 Minuten
    gefragt.clear()
    assert posten.tiktok_nachpruefen() == 0 and gefragt == []
    # der abgelehnte wird NICHT von selbst neu geschickt (kaeme sonst womoeglich doppelt an)
    with db._verbindung() as conn, conn.cursor() as cur:
        cur.execute("update soraya_veroeffentlichungen set aktualisiert = now() - interval '20 minutes' where id = %s;", (z2,))
        conn.commit()
    assert z2 not in [x["id"] for x in db.faellige_veroeffentlichungen(jetzt)]


# ---------------------------------------------------------------- Sprach-Lektorat
def test_lektorat_korrigiert_ungarisch_und_merkt_es(monkeypatch):
    monkeypatch.setenv("UMSCHREIBEN_SPRACHEN", "")      # hier nur das Korrektur-Lektorat
    posts = [{"art": "post", "titel": "Esti szívritule mára", "text": "Ma este szívritule. Te melyik jegy vagy? 👇",
              "_folien": [{"titel": "Esti szívritule", "text": "x"}], "hashtags": ["#horoszkop"]},
             {"art": "story", "titel": "Telihold", "text": "Szép estét"}]
    gesehen = {}

    def fake(system, frage, schema, **kw):
        gesehen["system"], gesehen["frage"] = system, frage
        return {"korrekturen": [{"alt": "szívritule", "neu": "szívrituálé"}, {"alt": "nicht im Text", "neu": "x"},
                                {"alt": "Szép", "neu": "Ein sehr langer neuer Text " * 10}]}
    monkeypatch.setattr(lektorat, "frage_json", fake)
    erledigt = lektorat.pruefen(posts, "hu")
    assert erledigt == ["szívritule → szívrituálé"]
    assert posts[0]["titel"] == "Esti szívrituálé mára" and posts[0]["_folien"][0]["titel"] == "Esti szívrituálé"
    assert posts[0]["text"].startswith("Ma este szívrituálé.")
    assert posts[0]["_lektorat"] == ["szívritule → szívrituálé"] and "_lektorat" not in posts[1]
    assert posts[1]["text"] == "Szép estét"            # zu lange "Korrektur" wird nicht eingesetzt
    assert "Hungarian" in gesehen["system"] and "Esti szívritule mára" in gesehen["frage"]


def test_lektorat_nur_fuer_gewaehlte_sprachen_und_fehlerfest(monkeypatch):
    aufrufe = []
    monkeypatch.setattr(lektorat, "frage_json", lambda *a, **k: aufrufe.append(1) or {"korrekturen": []})
    assert lektorat.sprachen() == {"hu", "de", "en", "it"}                 # Standard: alle vier Sprachen
    monkeypatch.setenv("LEKTORAT_SPRACHEN", "hu")
    assert lektorat.pruefen([{"art": "post", "text": "Hello"}], "en") == [] and not aufrufe
    monkeypatch.setenv("LEKTORAT_SPRACHEN", "hu,it")
    lektorat.pruefen([{"art": "post", "text": "Ciao"}], "it")
    assert aufrufe == [1]
    monkeypatch.setattr(lektorat, "frage_json", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("weg")))
    posts = [{"art": "post", "text": "Szia"}]
    assert lektorat.pruefen(posts, "hu") == [] and posts == [{"art": "post", "text": "Szia"}]


def test_neu_erstellen_behaelt_schon_gepostete_entwuerfe(fake_meta, frische_db):
    """Per Testpost-Knopf gepostet (Status bleibt "entwurf"): "Neu erstellen" darf ihn nicht loeschen, sonst faellt die
    Sperre "heute schon gepostet" weg und der neue Post ginge auf derselben Plattform ein zweites Mal raus."""
    _verbinde("instagram")
    posten.speichere_einstellungen({"sprache": "en", "plattformen": {"facebook": False, "instagram": True}})
    tagesplan.erstelle("en")
    feed = next(p for p in db.lade_posts(von=HEUTE, bis=HEUTE) if p["art"] == "post")
    zid = db.plane_veroeffentlichung(feed["id"], "instagram", datetime.now(himmel.WIEN), zurueckgeben=True)
    db.setze_veroeffentlichung(zid, "fertig", extern_id="ig1")
    assert db.lade_post(feed["id"])["status"] == "entwurf"
    tagesplan.erstelle("en", erzwingen=True)
    assert db.lade_post(feed["id"]) is not None                # bleibt erhalten
    assert [p["id"] for p in db.lade_posts(von=HEUTE, bis=HEUTE) if p["art"] == "post"] == [feed["id"]]   # kein zweiter


def test_pinterest_alte_test_pinnwand_wird_ersetzt(monkeypatch, frische_db):
    """Nach "Standard access": die gemerkte Pinnwand stammt noch aus dem Testmodus -> neue echte anlegen und nochmal."""
    import pinterest
    monkeypatch.delenv("PINTEREST_SANDBOX", raising=False)
    db.setze_einstellung(pinterest.SCHLUESSEL, {"token": "tok", "laeuft_ab": time.time() + 30 * 86400,
                                                 "pinnwaende": {"en": "ALT"}})
    pins, boards = [], []

    def fake_post(url, data=None, json=None, headers=None, timeout=None):
        if url.endswith("/pins"):
            pins.append(json["board_id"])
            if json["board_id"] == "ALT":
                return SimpleNamespace(status_code=400, content=b"1", text="",
                                       json=lambda: {"message": "Cannot add non-sandbox pins on sandbox boards."})
            return SimpleNamespace(status_code=201, content=b"1", text="", json=lambda: {"id": "P1"})
        if url.endswith("/boards"):
            boards.append(json["name"])
            if json["name"] == pinterest.PINNWAENDE["en"]:          # Name noch von der Test-Pinnwand belegt
                return SimpleNamespace(status_code=400, content=b"1", text="", json=lambda: {
                    "message": "Try a different name. You already have a board with this name!"})
            return SimpleNamespace(status_code=201, content=b"1", text="", json=lambda: {"id": "NEU"})
        raise AssertionError(url)

    def fake_get(url, params=None, headers=None, timeout=None):
        if url.endswith("/boards"):     # die alte Pinnwand heisst gleich -> darf nicht wieder genommen werden
            return SimpleNamespace(status_code=200, content=b"1", text="", json=lambda: {"items": [
                {"id": "ALT", "name": pinterest.PINNWAENDE["en"]}]})
        raise AssertionError(url)
    monkeypatch.setattr(pinterest.requests, "post", fake_post)
    monkeypatch.setattr(pinterest.requests, "get", fake_get)
    out = pinterest.poste_pin(b"jpg", "T", "B", "https://x", "en")
    assert out["id"] == "P1" and pins == ["ALT", "NEU"]
    assert boards == [pinterest.PINNWAENDE["en"], pinterest.PINNWAENDE_AUSWEICH["en"][0]]
    assert pinterest.zugang()["pinnwaende"] == {"en": "NEU"}
    assert pinterest.poste_pin(b"jpg", "T", "B", "https://x", "en")["id"] == "P1" and pins[-1] == "NEU"


def test_pinterest_zahlen_ins_cockpit(monkeypatch, frische_db):
    """Pinterest: Anzeigen = erreicht, Gespeichert zaehlt als Reaktion, Follower werden gemerkt."""
    import pinterest, cockpit
    monkeypatch.delenv("PINTEREST_SANDBOX", raising=False)
    db.setze_einstellung(pinterest.SCHLUESSEL, {"token": "tok", "laeuft_ab": time.time() + 30 * 86400})
    p = db.speichere_posts([{"art": "post", "titel": "Pin", "text": "x"}], quelle="tagesplan", geplant_fuer=HEUTE)[0]
    alt = db.speichere_posts([{"art": "story", "titel": "Alt", "text": "x"}], quelle="tagesplan", geplant_fuer=HEUTE)[0]
    for post, pid in ((p, "PIN1"), (alt, "SANDBOX9")):
        zid = db.plane_veroeffentlichung(post["id"], "pinterest", datetime.now(himmel.WIEN), zurueckgeben=True)
        db.setze_veroeffentlichung(zid, "fertig", extern_id=pid)

    def fake_get(url, params=None, headers=None, timeout=None):
        if url.endswith("/pins/PIN1/analytics"):
            assert "IMPRESSION" in params["metric_types"]
            return SimpleNamespace(status_code=200, content=b"1", text="", json=lambda: {"all": {"summary_metrics": {
                "IMPRESSION": 28, "SAVE": 2, "PIN_CLICK": 3, "OUTBOUND_CLICK": 1}}})
        if url.endswith("/pins/SANDBOX9/analytics"):            # Pin aus dem Testmodus: gibt es nicht
            return SimpleNamespace(status_code=404, content=b"1", text="", json=lambda: {"message": "Pin not found."})
        if url.endswith("/user_account"):
            return SimpleNamespace(status_code=200, content=b"1", text="", json=lambda: {"follower_count": 4})
        raise AssertionError(url)
    monkeypatch.setattr(pinterest.requests, "get", fake_get)
    z = posten.zahlen_pinterest(datetime.now(himmel.WIEN) - timedelta(days=14))
    assert [x["anzeigen"] for x in z] == [28]
    assert posten.follower_stand("pinterest_follower")["follower"] == 4
    assert posten.abruf_stand()["pinterest"]["ok"] == 1 and posten.abruf_stand()["pinterest"]["fehler"] == 1
    zeilen = db.lade_cockpit_zeilen(datetime.now(himmel.WIEN) - timedelta(days=1))
    pin = cockpit.beitraege(zeilen)
    x = next(b for b in pin if b["id"] == p["id"])["plattformen"]["pinterest"]
    assert x["erreicht"] == 28 and x["reaktionen"] == 2 and x["aufrufe"] == 4
    assert cockpit.verbunden()["pinterest"] is True


def test_symbole_und_lebensphasen():
    """Symbol statt grossem Mond (mit eigener Farbwelt), Claude-Wahl oder Ersatz je Format; zwei Lebensphasen je Tag."""
    import medien, symbole
    p = {"id": 3, "art": "post", "sprache": "de", "titel": "Liebe braucht Raum", "text": "x",
         "meta": {"thema": "Liebe & Beziehung", "motiv": "herz", "phase_index": 4, "beleuchtung": 99}}
    st = medien.stil(p)
    assert st["aufbau"] == "symbol" and st["symbol"] == "herz" and st["palette"] == "rose"
    assert medien.bild(p, "feed").size == (1080, 1350) and medien.bild({**p, "art": "story"}, "story").size == (1080, 1920)
    assert medien.stil({**p, "meta": {"thema": "Mitmachen", "motiv": "herz", "bild_punkte": ["a", "b"]}})["aufbau"] == "umfrage"
    assert medien.stil({**p, "meta": {"motiv": "unbekannt"}})["symbol"] is None
    assert symbole.waehle("kerze", "Ritual", 5, "post") == "kerze"
    assert symbole.waehle(None, "Ritual", 5, "post") in symbole.NACH_THEMA["Ritual"]
    assert all(symbole.motiv(m, 64).size == (64, 64) for m in symbole.MOTIVE)
    assert len(symbole.MOTIVE) == 22 and set(symbole.MOTIV_PALETTE) == set(symbole.MOTIVE) == set(symbole.BEDEUTUNG)
    assert all(medien.PALETTEN.get(pal) for pal in symbole.MOTIV_PALETTE.values())
    # schon vergeben -> anderes Symbol, moeglichst passend zum Format
    assert symbole.waehle("kerze", "Ritual", 5, "post", meiden={"kerze"}) in set(symbole.NACH_THEMA["Ritual"]) - {"kerze"}
    assert symbole.waehle(None, "Ritual", 5, "post", meiden=set(symbole.NACH_THEMA["Ritual"])) not in symbole.NACH_THEMA["Ritual"]
    rahmen = {medien.stil({**p, "id": i})["rahmen"] for i in range(8)}
    assert rahmen == set(medien.SYMBOL_RAHMEN)
    a, b = tagesplan.lebensphasen(HEUTE)
    assert a != b and a in tagesplan.LEBENSPHASEN and b in tagesplan.LEBENSPHASEN
    assert "motiv" in tagesplan.SCHEMA["properties"]["posts"]["items"]["required"]


def test_tagesplan_merkt_symbol_und_lebensphase(frische_db):
    tagesplan.erstelle("en")
    frage = next(x["frage"] for x in frische_db if "Symbole für" in x["frage"])
    assert "herz:" in frage and "Erzählform heute" not in frage and "Lebensphasen heute" not in frage
    posts = [p for p in db.lade_posts(von=HEUTE, bis=HEUTE) if p["sprache"] == "en"]
    import symbole
    for p in posts:
        assert p["meta"]["motiv"] in symbole.MOTIVE              # Ersatz je Format, wenn Claude keins liefert
    assert len({p["meta"]["motiv"] for p in posts}) == len(posts)    # jeder Post des Tages ein anderes Symbol


def test_zweites_reel_nicht_auf_linkedin(fake_meta, frische_db):
    """Das 2. Reel geht nicht auf LinkedIn; schon geplante alte LinkedIn-Termine dafuer werden abgebrochen."""
    p = db.speichere_posts([{"art": "reel", "titel": "R2", "text": "x"}], quelle="tagesplan", geplant_fuer=HEUTE,
                           meta={"reel_nr": 2})[0]
    assert posten.platz(p) == "reel2" and posten.NUR_ERSTES_REEL == {"linkedin"}
    zid = db.plane_veroeffentlichung(p["id"], "linkedin", datetime.now(himmel.WIEN) - timedelta(minutes=5), zurueckgeben=True)
    db.aendere_post(p["id"], {"status": "freigegeben"})
    posten.fuehre_aus(e=posten.einstellungen())
    t = next(x for x in db.lade_veroeffentlichungen(datetime.now(himmel.WIEN) - timedelta(days=1), datetime.now(himmel.WIEN) + timedelta(days=1))
             if x["id"] == zid)
    assert t["status"] == "abgebrochen" and t["fehler"] == posten.REEL2_NUR


def test_tiktok_html_fehler_verstaendlich():
    import tiktok
    html = "<HTML><HEAD><TITLE>Error</TITLE></HEAD><BODY>An error occurred while processing your request.</BODY></HTML>"
    with pytest.raises(tiktok.TikTokFehler) as ex:
        tiktok._antwort(SimpleNamespace(status_code=503, json=lambda: (_ for _ in ()).throw(ValueError()), text=html))
    assert "Störung bei TikTok" in str(ex.value) and "<HTML>" not in str(ex.value)


def test_leerer_hook_wird_erkannt():
    import redaktion
    reel = {"art": "reel", "titel": "Ikrek, Vízöntő, Bika", "hashtags": "#horoszkop #ikrek #bika",
            "text": "Ma este nektek szól ez.\n\nValami szép. Te melyik jegy vagy? Írd meg 👇",
            "skript": {"hook": "Ma este nektek szól ez", "einblendungen": ["a", "b"]}}
    b = redaktion.pruefe_post(reel, "hu")
    assert redaktion.leer(b) and not redaktion.schwer(b)
    reel["skript"]["hook"] = "Ma este végre kimondjátok, amit érzetek"
    reel["text"] = "Ma este végre kimondjátok, amit érzetek.\n\nValami szép. Te melyik jegy vagy? Írd meg 👇"
    assert not redaktion.leer(redaktion.pruefe_post(reel, "hu"))


def test_lebensthemen_wechseln_taeglich():
    from datetime import date, timedelta
    import tagesplan
    tage = [tagesplan.lebensthemen(date(2026, 11, 1) + timedelta(d), "hu") for d in range(7)]
    assert all(a != b for a, b in tage)
    assert len({a for a, _ in tage}) == 7 and len({b for _, b in tage}) == 7


def test_pinterest_video_pin(monkeypatch, frische_db):
    import pinterest
    monkeypatch.setattr(pinterest, "gueltiger_token", lambda: "tok")
    monkeypatch.setattr(pinterest, "pinnwand", lambda sprache, token=None, ohne=None: "B-" + sprache)
    monkeypatch.setattr(pinterest.time, "sleep", lambda s: None)
    gesendet, staende = [], iter(["processing", "succeeded"])

    def fake_post(url, data=None, json=None, headers=None, timeout=None, files=None):
        gesendet.append((url, json or data, files))
        if url.endswith("/media"):
            return SimpleNamespace(status_code=201, content=b"1", text="", json=lambda: {
                "media_id": "M1", "upload_url": "https://upload.example/s3", "upload_parameters": {"key": "k"}})
        if url == "https://upload.example/s3":
            return SimpleNamespace(status_code=204, content=b"", text="")
        if url.endswith("/pins"):
            return SimpleNamespace(status_code=201, content=b"1", text="", json=lambda: {"id": "PV"})
        raise AssertionError(url)

    def fake_get(url, params=None, headers=None, timeout=None):
        assert url.endswith("/media/M1")
        st = next(staende)
        return SimpleNamespace(status_code=200, content=b"1", text="", json=lambda: {"status": st})
    monkeypatch.setattr(pinterest.requests, "post", fake_post)
    monkeypatch.setattr(pinterest.requests, "get", fake_get)
    monkeypatch.setattr(posten.paket, "_rendere_video", lambda p: b"mp4")
    reel = {"id": 8, "art": "reel", "sprache": "en", "titel": "Libra, Gemini, Aquarius", "text": "Air signs tonight.",
            "hashtags": "#astrology", "meta": {"reel_nr": 2}}
    out = posten.veroeffentliche({"plattform": "pinterest"}, reel)
    assert out["id"] == "PV"
    assert gesendet[1][2]["file"][1] == b"mp4" and gesendet[1][1] == {"key": "k"}
    pin = gesendet[-1][1]
    assert pin["media_source"] == {"source_type": "video_id", "media_id": "M1", "cover_image_key_frame_time": 2}
    assert pin["board_id"] == "B-en"              # drei Zeichen -> keine Zeichen-Pinnwand, sondern die Sprach-Pinnwand


def test_pin_extras_folien_und_sternzeichen(monkeypatch, frische_db):
    import pin_extras
    import pinterest
    heute = date(2026, 11, 9)
    p = db.speichere_posts([{"art": "post", "titel": "Drei Wege", "text": "Text.", "hashtags": "#astrology"}],
                           quelle="tagesplan", geplant_fuer=heute,
                           meta={"folien": [{"titel": "Erstens", "text": "A"}, {"titel": "Zweitens", "text": "B"},
                                            {"titel": "Drittens", "text": "C"}]})[0]
    db.plane_veroeffentlichung(p["id"], "pinterest", datetime(2026, 11, 9, 12, 0, tzinfo=himmel.WIEN))
    jetzt = datetime(2026, 11, 9, 12, 5, tzinfo=himmel.WIEN)
    assert pin_extras.planen({}, jetzt) == 0                  # Titel-Pin noch nicht erschienen
    zid = db.faellige_veroeffentlichungen(jetzt)[0]["id"]
    db.setze_veroeffentlichung(zid, "fertig", extern_id="P1")
    with db._verbindung() as conn, conn.cursor() as cur:            # Titel-Pin erschien um 12:05
        cur.execute("update soraya_veroeffentlichungen set aktualisiert = %s where id = %s;", (jetzt, zid))
        conn.commit()
    assert pin_extras.planen({}, jetzt) == 4                  # 3 Folien + Sternzeichen-Pin
    assert pin_extras.planen({}, jetzt) == 0                  # nicht doppelt
    gepostet = []
    monkeypatch.setattr(pinterest, "poste_pin", lambda bild, titel, text, link, sprache, alt=None, zeichen=None:
                        gepostet.append((titel, link, zeichen, len(text))) or {"id": f"X{len(gepostet)}"})
    monkeypatch.setattr(posten.paket.medien, "folie", lambda post, nr, video=False: __import__("PIL.Image").Image.new("RGB", (10, 10)))
    monkeypatch.setattr(posten.paket.medien, "bild", lambda post, f="feed": __import__("PIL.Image").Image.new("RGB", (10, 10)))
    assert pin_extras.ausfuehren(jetzt) == []                 # noch nichts faellig
    spaeter = datetime(2026, 11, 9, 21, 0, tzinfo=himmel.WIEN)
    erg = pin_extras.ausfuehren(spaeter)
    assert sorted(e["art"] for e in erg) == ["folie2", "folie3", "folie4", "zeichen"] and all(e["status"] == "fertig" for e in erg)
    zeichen_pin = next(g for g in gepostet if "?q=pin-" in g[1])
    assert zeichen_pin[2] is not None and "/sternzeichen/" in zeichen_pin[1] and zeichen_pin[3] <= 500
    assert any(g[0].startswith("Erstens") for g in gepostet)
    # Zahlen der Zusatz-Pins zaehlen zum Feed-Post
    monkeypatch.setattr(pinterest, "verbindung", lambda: {"verbunden": True, "sandbox": False})
    monkeypatch.setattr(pinterest, "gueltiger_token", lambda: "tok")
    monkeypatch.setattr(pinterest, "follower", lambda token=None: 5)
    monkeypatch.setattr(pinterest, "pin_zahlen", lambda pid, token=None: {"anzeigen": 10, "gespeichert": 1, "klicks": 0, "link_klicks": 1})
    posten.zahlen_pinterest(datetime(2026, 11, 1, tzinfo=himmel.WIEN))
    with db._verbindung() as conn, conn.cursor() as cur:
        cur.execute("select reichweite from soraya_veroeffentlichungen where post_id = %s and plattform = 'pinterest';", (p["id"],))
        assert cur.fetchone()["reichweite"] == 50
    assert pin_extras.stand(400)["anzahl"] == {"fertig": 4}             # Test-Datum 9.11. -- Fenster gross genug


def test_sternzeichen_pin_wechselt():
    import pin_extras
    tage = [pin_extras.wahl(date(2026, 11, 1) + timedelta(d), "hu") for d in range(12)]
    assert len({z for z, _ in tage}) == 12
    assert pin_extras.wahl(date(2026, 11, 1), "hu")[1] != pin_extras.wahl(date(2026, 11, 13), "hu")[1]


def test_tageszeit_pruefung():
    z = {"story": "05:00", "reel": "05:00", "post": "12:00", "reel2": "21:00"}
    assert tagesplan.tageszeit_befunde({"art": "reel", "text": "Te mit engednél el ma este?"}, z)
    assert not tagesplan.tageszeit_befunde({"art": "reel", "_reel_nr": 2, "text": "Ma este végre kimondod."}, z)
    assert tagesplan.stil_befunde({"text": "A Hold mindössze 1 százalékban látszik, szó szerint eltűnik."}, "hu") == [
        tagesplan.STIL + ": Prozentzahl im Text („1 százalékban“) – sag es als Bild", tagesplan.STIL + ": „szó szerint“ (englisch „literally“) – weglassen"]
    assert tagesplan.tageszeit_befunde({"art": "reel", "_reel_nr": 2, "text": "This morning you knew it."}, z)
    assert not tagesplan.tageszeit_befunde({"art": "post", "text": "Heute ist ein guter Tag."}, z)


def test_reels_brauchen_sternzeichen():
    assert tagesplan.zeichen_befunde({"art": "reel", "skript": {"hook": "Mikor csináltál utoljára valamit?"}})
    assert not tagesplan.zeichen_befunde({"art": "reel", "skript": {"hook": "Skorpió, holnap kialszik"}})
    assert tagesplan.zeichen_befunde({"art": "reel", "_reel_nr": 2, "skript": {"hook": "Skorpió: ma este csend van"}})
    assert not tagesplan.zeichen_befunde({"art": "reel", "_reel_nr": 2, "skript": {"hook": "Bika, Mérleg, Rák: ma a pénz a téma"}})
    assert not tagesplan.zeichen_befunde({"art": "post", "text": "x"})


def test_reel_ohne_fachwoerter():
    r = lambda ein: {"art": "reel", "skript": {"hook": "Kos, a Hold ma egy titkot súg neked", "einblendungen": ein}}  # noqa: E731
    assert tagesplan.stil_befunde(r(["A Vénusz négyszöget alkot a Marssal"]), "hu")
    assert tagesplan.stil_befunde(r(["A Mars együttállása ma erőt ad"]), "hu")
    assert not tagesplan.stil_befunde(r(["Írd meg ma azt az üzenetet, amit halogatsz"]), "hu")
    assert tagesplan.stil_befunde({"art": "reel", "skript": {"hook": "Widder, heute ein Quadrat", "einblendungen": []}}, "de")
    assert not tagesplan.stil_befunde({"art": "post", "text": "Venus im Quadrat"}, "de")     # nur Reels
    assert "VERSTÄNDLICH OHNE VORWISSEN" in tagesplan.SYSTEM_PROMPT


def test_reel_ausblick_und_vollmond_zeichen(monkeypatch):
    import posten
    import reel
    from datetime import date as _d
    monkeypatch.setattr(tagesplan, "reel2_format", _REEL2_ECHT)                         # echte Wochen-Zuordnung
    zweites = {"id": 1, "art": "reel", "sprache": "hu", "geplant_fuer": _d(2026, 11, 24), "meta": {"reel_nr": 2},
               "text": "Oroszlán, ma 3 jel kedvez neked.\n\nTe melyik jegy vagy?", "hashtags": "#oroszlán #horoszkóp #telihold"}
    assert reel.ausblick(zweites) == "Holnap: Az asztrológia röviden"                        # Mittwoch = Mythos & Wissen
    assert reel.ausblick(dict(zweites, meta={})) == "Ma este: Egyet kivéve"               # 1. Reel: heute Abend (Di = Rätsel)
    t = posten.text_fuer(zweites, "facebook")
    assert "Holnap: Az asztrológia röviden" in t and len(t) <= posten.GESAMT_MAX and t.count("#") >= 3
    assert reel.ausblick({"art": "reel", "sprache": "hu"}) == ""                         # ohne Datum kein Ausblick
    # Vollmond 24.11.2026 steht in den Zwillingen (Sonne im Schuetzen), Neumond im Zeichen der Sonne
    assert himmel.mondereignis_zeichen(_d(2026, 11, 24), True) == "Gem"
    assert himmel.mondereignis_zeichen(_d(2026, 11, 9), False) == "Sco"


def test_erstes_reel_immer_neugier():
    assert "Neugier-Lücke" in tagesplan.SYSTEM_PROMPT and "korábban ébredsz" in tagesplan.SYSTEM_PROMPT
    t = redaktion.thema_text({"name": "X", "auftrag": "a", "aufforderung": {"auftrag": "b"},
                              "hook_stil": {"auftrag": "Alltags-Szene"}}, "Link in Bio")
    assert "erste Reel folgt immer der Neugier-Regel" in t


def test_zweites_reel_format_je_wochentag():
    from datetime import date as _d
    # 16.11.2026 = Montag
    fmts = [tagesplan.REEL2_FORMATE[_d(2026, 11, 16 + i).weekday()] for i in range(7)]
    monkeypatch_reel2 = tagesplan.REEL2_FORMATE.get
    assert fmts == ["woche", "raetsel", "wissen", "titok", "stopp", "kapcsolat", "dreier"]     # seit 09.12.
    tagesplan.reel2_format = lambda tag: monkeypatch_reel2(tag.weekday())      # echte Zuordnung (Fixture stellt es zurueck)
    assert "einem Wort" in tagesplan.reel2_text(_d(2026, 11, 16))             # Montag: Deine Woche in einem Wort
    assert "Mythos" in tagesplan.reel2_text(_d(2026, 11, 18))
    assert _REEL2_ECHT(_d(2026, 12, 21)) == "anlass" and _REEL2_ECHT(_d(2026, 12, 22)) == "raetsel"   # Napforduló
    assert tagesplan.zeichen_befunde(r2_ := {"art": "reel", "_reel_nr": 2, "skript": {"hook": "Mindenkit felvidítasz."}}, "raetsel")
    assert not tagesplan.zeichen_befunde({**r2_, "skript": {"hook": "Oroszlán, mindenkit felvidítasz."}}, "raetsel")
    assert not tagesplan.zeichen_befunde({**r2_, "skript": {"hook": "Miért pont 12 csillagjegy van?"}}, "wissen")
    assert tagesplan.reel2_text(_d(2026, 11, 22)) == ""                       # Sonntag: App-Reel
    r2 = lambda hook, ein=(): {"art": "reel", "_reel_nr": 2, "skript": {"hook": hook, "einblendungen": list(ein)}}  # noqa: E731
    # Elemente-Check: drei Zeichen EINES Elements
    assert not tagesplan.zeichen_befunde(r2("Kos, Oroszlán, Nyilas: ma bennetek ég a tűz"), "element")
    assert tagesplan.zeichen_befunde(r2("Kos, Bika, Nyilas: ma bennetek ég a tűz"), "element")
    # Stopp bei deinem Zeichen: Hook ohne Namen, aber 12 Zeilen Widder bis Fische
    zwoelf = [f"{n}: schön" for n in ("Widder", "Stier", "Zwillinge", "Krebs", "Löwe", "Jungfrau", "Waage", "Skorpion",
                                       "Schütze", "Steinbock", "Wassermann", "Fische")]
    assert not tagesplan.zeichen_befunde(r2("Stopp bei deinem Zeichen", zwoelf), "stopp")
    assert tagesplan.zeichen_befunde(r2("Stopp bei deinem Zeichen", zwoelf[:5]), "stopp")
    woerter = [z.split(":")[0] + ": Mut" for z in zwoelf]
    assert not tagesplan.zeichen_befunde(r2("Deine Woche in einem Wort", woerter), "woche")
    lang = [z.split(":")[0] + ": ein ganz schöner Tag" for z in zwoelf]
    assert tagesplan.zeichen_befunde(r2("Deine Woche in einem Wort", lang), "woche")        # mehr als zwei Woerter
    # Wähl eine Karte: keine Zeichen nötig, aber 3 Karten
    karten = ["Karte 1: a", "Karte 2: b", "Karte 3: c"]
    assert not tagesplan.zeichen_befunde(r2("Wähl eine Karte: 1, 2 oder 3", karten), "karte")
    assert tagesplan.zeichen_befunde(r2("Wähl eine Karte: 1, 2 oder 3", karten[:2]), "karte")
    # Glückspilze wie Drei-Zeichen
    assert tagesplan.zeichen_befunde(r2("Heute habt ihr Glück"), "glueck")


def test_reel_formate_rendern(tmp_path):
    import reel
    basis = {"art": "reel", "sprache": "de", "titel": "x", "text": "x"}
    zwoelf = [f"{n}: ein schöner Tag" for n in ("Widder", "Stier", "Zwillinge", "Krebs", "Löwe", "Jungfrau", "Waage",
                                                 "Skorpion", "Schütze", "Steinbock", "Wassermann", "Fische")]
    post = basis | {"id": 1, "meta": {"reel_nr": 2, "reel_format": "stopp"},
                    "skript": {"hook": "Stopp bei deinem Zeichen", "einblendungen": zwoelf, "szenen": [], "schluss": ""}}
    assert len(reel.texte(post)[0]) == 13
    plan, _, dauer = reel.zeitplan(reel.texte(post)[0], kurz=True)
    assert dauer < 30
    post = basis | {"id": 2, "meta": {"reel_nr": 2, "reel_format": "karte"},
                    "skript": {"hook": "Wähl eine Karte: 1, 2 oder 3", "einblendungen": ["Karte 1: a b", "Karte 2: c d", "Karte 3: e f"],
                               "szenen": [], "schluss": ""}}
    assert reel.drei_zeichen(post) == []
    assert reel.erstelle(post, str(tmp_path / "k.mp4"))["sekunden"] > 10
    import paket
    stumm = paket.ohne_musik((tmp_path / "k.mp4").read_bytes())       # "Ohne Musik herunterladen"
    assert stumm[4:8] == b"ftyp" and len(stumm) > 10000


def test_facebook_reel_zahlen_ueber_video_insights(monkeypatch):
    import meta

    def fake_get(url, **params):
        if url.endswith("/video_insights"):
            return {"data": [{"values": [{"value": {"like": 4, "love": 2}}]}]}
        raise meta.MetaFehler("Meta: (#100) Tried accessing nonexisting field (reactions)")
    monkeypatch.setattr(meta, "_get", fake_get)
    zahlen, k = meta._fb_zahlen_eines("V1", "reel", "S", "tok")
    assert zahlen["reaktionen"] == 6 and k == "V1"


def test_himmel_mit_planeten_und_betroffenen_zeichen():
    sky = {"moon": {"phase_index": 0, "illumination": 0, "sign": "Sco"}, "sun": {"sign": "Sco"},
           "retrograde": [], "retrograde_soon": [],
           "planets": [{"key": "Venus", "sign": "Lib", "degree": 3.2, "retrograde": True}, {"key": "Moon", "sign": "Sco"}],
           "aspects": [{"a": "Sun", "b": "Moon", "aspect": "conjunction", "orb": 0.5}],
           "signs_today": [{"sign": "Sco", "score": 13, "reasons": ["moon_in", "new_moon_in"]},
                           {"sign": "Tau", "score": 5, "reasons": ["moon_opposite", "ruler_retro:Venus"]},
                           {"sign": "Gem", "score": 0, "reasons": []}]}
    info = himmel.aufbereiten(sky, date(2026, 11, 9), "de")
    t = himmel.als_text(info)
    assert "Venus in Waage (rückläufig)" in t and "Sonne Konjunktion Mond" in t
    z = tagesplan.zeichen_text("de", info)
    assert "Skorpion: Mond im Zeichen; Neumond im Zeichen" in z and "Stier: Mond gegenüber; Herrscher Venus rückläufig" in z
    assert "Zwillinge" not in z                       # 0 Punkte -> nicht angesprochen
    assert tagesplan.zeichen_text("de", himmel.aufbereiten({**sky, "signs_today": []}, date(2026, 11, 9), "de")) is not None


def test_drei_zeichen_reihe_im_reel():
    p = {"art": "reel", "meta": {"reel_nr": 2}, "skript": {"hook": "Bika, Mérleg, Rák: ma a pénz a téma"}}
    assert reel.drei_zeichen(p) == [1, 6, 3]
    assert reel.drei_zeichen({**p, "meta": {}}) == []                                  # nur das zweite Reel
    assert reel.drei_zeichen({**p, "skript": {"hook": "Bika: ma a pénz"}}) == []       # nur ein Zeichen


def test_nachbessern_nur_der_fehlerhafte_eintrag(monkeypatch):
    monkeypatch.setenv("LEKTORAT_SPRACHEN", "xx")
    monkeypatch.setattr(tagesplan, "_posten_zeiten", lambda: {})
    for f in ("zeichen_text", "botschaften_text"):
        monkeypatch.setattr(tagesplan, f, lambda *a, **k: "")
    aufrufe = []

    def fake(system, frage, schema, **k):
        aufrufe.append(schema)
        if "post" in schema["properties"]:                       # gezieltes Nachbessern
            assert "ZWEITE Reel" in frage
            d = _vier_eintraege("en")["posts"][-1]
            return {"post": dict(d, skript=dict(d["skript"], hook="Scorpio, Taurus, Leo: tonight you choose rest"))}
        d = _vier_eintraege("en")
        d["posts"][-1] = dict(d["posts"][-1], skript=dict(d["posts"][-1]["skript"], hook="Someone asked too much"))
        return d
    monkeypatch.setattr(tagesplan, "frage_json", fake)
    info = himmel.aufbereiten({"moon": {"phase_index": 0, "illumination": 0, "sign": "Sco"}, "sun": {"sign": "Sco"},
                               "retrograde": [], "retrograde_soon": []}, date(2026, 11, 9), "en")
    posts = tagesplan.schreibe_posts(info, "en", [])
    assert len(aufrufe) == 3                                    # Entwurf, Korrektur (gleich schlecht), Nachbessern
    assert posts[-1]["skript"]["hook"].startswith("Scorpio, Taurus, Leo:") and posts[-1]["_reel_nr"] == 2
    assert not tagesplan.hart(posts[-1]["_pruefung"])


def test_kurztext_mit_emoji_und_allen_zeichen_hashtags(frische_db):
    p = db.speichere_posts([{"art": "reel", "titel": "Skorpió, Vízöntő, Mérleg", "sprache": "hu",
                             "text": "Skorpió, Vízöntő, Mérleg: ma furcsát álmodtok.\n\nValami.\n\nMelyik jegy vagy? Írd meg kommentben.",
                             "hashtags": "#újhold #horoszkóp"}], quelle="tagesplan", geplant_fuer=HEUTE)[0]
    t = posten.text_fuer(p, "facebook")
    assert t.startswith("Skorpió, Vízöntő, Mérleg: ma furcsát álmodtok. ♏️♒️♎️") and "kommentben. 👇" in t
    tags = t.split("\n\n")[-1].split()
    # Reel mit Datum: der Ausblick auf morgen hat Vorrang vor den Hashtags 4-8 (mindestens 3 bleiben)
    assert {"#skorpió", "#vízöntő", "#mérleg"} <= set(tags) and len(tags) >= 3 and "🔮" in t
    r = client.get(f"/posten/text/{p['id']}?plattform=facebook", headers=AUTH).json()
    assert r["text"] == t and r["zeichen"] <= 200 and r["hashtags"] == len(tags)
    assert client.get(f"/posten/text/{p['id']}?plattform=xyz", headers=AUTH).status_code == 400


def test_gesamt_hoechstens_200_mit_hashtags():
    p = {"id": 9, "art": "reel", "sprache": "hu", "titel": "Bak, Bika, Rák",
         "text": "Bak, Bika, Rák: ma visszatér egy régi barátság.\n\nValami.\n\nKinek a neve jutott eszedbe elsőként? Írd meg kommentben!",
         "hashtags": "#bakjegy #rákjegy #barátnőihoroszkóp #holdfázis", "meta": {}}
    for pl in ("facebook", "instagram", "tiktok"):
        t = posten.text_fuer(p, pl)
        assert len(t) <= 200 and t.split("\n\n")[-1].count("#") >= 3, pl


def test_neufassung_ungarisch_schreibt_natuerlich_um(monkeypatch):
    posts = [{"art": "reel", "titel": "Vízöntő, Bika, Halak", "untertitel": "Ma este otthonotok mesébe illővé válik",
              "text": "Vízöntő, Bika, Halak: ma este otthonotok melegebb lesz.\n\nVízöntő, a Hold ma nálad jár.",
              "hashtags": ["#vízöntő", "#esthangulat"],
              "skript": {"hook": "Vízöntő, Bika, Halak: ma este otthonotok melegebb lesz.", "szenen": [],
                         "einblendungen": ["Vízöntő: a Hold ma nálad jár.", "Bika: puha takaró."], "schluss": ""}},
             {"art": "story", "titel": "Telihold", "text": "Szép estét", "hashtags": [], "_bild_punkte": ["A", "B"]}]
    gesehen = {}

    def fake(system, frage, schema, **kw):
        gesehen["system"], gesehen["frage"], gesehen["schema"] = system, frage, schema
        return {"posts": [
            {"titel": "Vízöntő, Bika, Halak", "untertitel": "Meghitt este vár rátok", "text": "MÁS ELSŐ SOR\n\nVízöntő, a Hold ma a jegyedben jár.",
             "hook": "Vízöntő, Bika, Halak: meghitt este vár rátok.", "schluss": "", "szenen": [],
             "einblendungen": ["Vízöntő: a Hold ma a jegyedben jár.", "Bika: jólesik egy puha takaró."], "bild_punkte": [],
             "folien": [], "hashtags": ["#vízöntő", "#estihangulat"]},
            {"titel": "Telihold", "untertitel": "", "text": "Szép estét", "hook": "", "schluss": "", "szenen": [],
             "einblendungen": [], "bild_punkte": ["A"], "folien": [], "hashtags": []}]}
    monkeypatch.setattr(lektorat, "frage_json", fake)
    erledigt = lektorat.pruefen(posts, "hu")
    p = posts[0]
    assert "REWRITE MODE" in gesehen["system"] and "posts" in gesehen["schema"]["properties"]
    assert "mesébe illővé" in gesehen["frage"]
    assert p["untertitel"] == "Meghitt este vár rátok" and p["hashtags"] == ["#vízöntő", "#estihangulat"]
    assert p["skript"]["einblendungen"][0] == "Vízöntő: a Hold ma a jegyedben jár."
    # Hook und erste Textzeile bleiben gleich (Facebook zeigt die erste Zeile)
    assert p["text"].split("\n", 1)[0] == p["skript"]["hook"] == "Vízöntő, Bika, Halak: meghitt este vár rátok."
    assert "Vízöntő, a Hold ma a jegyedben jár." in p["text"]
    assert any("#esthangulat" in x for x in p["_lektorat"]) and erledigt
    # Liste mit falscher Länge wird nicht übernommen, unveränderter Post bleibt ohne Vermerk
    assert posts[1]["_bild_punkte"] == ["A", "B"] and "_lektorat" not in posts[1]


def test_neufassung_fehler_faellt_auf_korrekturen_zurueck(monkeypatch):
    aufrufe = []

    def fake(system, frage, schema, **kw):
        aufrufe.append("posts" in schema["properties"])
        if "posts" in schema["properties"]:
            return {"posts": []}                       # falsche Anzahl -> Fehler
        return {"korrekturen": [{"alt": "szívritule", "neu": "szívrituálé"}]}
    monkeypatch.setattr(lektorat, "frage_json", fake)
    posts = [{"art": "post", "titel": "Esti szívritule", "text": "Ma este jó."}]
    assert lektorat.pruefen(posts, "hu") == ["szívritule → szívrituálé"] and aufrufe == [True, False]
    monkeypatch.setenv("UMSCHREIBEN_SPRACHEN", "")
    aufrufe.clear()
    lektorat.pruefen([{"art": "post", "titel": "x y z", "text": "Ma"}], "hu")
    assert aufrufe == [False]                          # abgeschaltet: nur Korrektur-Lektorat


def test_stock_echtes_video(monkeypatch, tmp_path):
    import stock
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    assert not stock.soll_echt({"id": 5}) and stock.fuer_reel({"id": 5}, "wasser") is None       # ohne Schluessel: wie bisher
    v = {"id": 7, "duration": 12, "url": "u", "video_files": [
        {"link": "a", "width": 1920, "height": 1080}, {"link": "b", "width": 1080, "height": 1920},
        {"link": "c", "width": 720, "height": 1280}, {"link": "d", "width": 2160, "height": 3840}]}
    assert stock.beste_datei(v)["link"] == "b"
    monkeypatch.setenv("PEXELS_API_KEY", "x")
    monkeypatch.setenv("STOCK_ANTEIL", "1")
    monkeypatch.setenv("STOCK_DIR", str(tmp_path))

    class Antwort:
        def __init__(self, daten=None, inhalt=b""):
            self.daten, self.inhalt = daten, inhalt
        def raise_for_status(self):
            pass
        def json(self):
            return self.daten
        def iter_content(self, n):
            yield self.inhalt
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
    aufrufe = []
    def fake_get(url, **kw):
        aufrufe.append(url)
        return Antwort({"videos": [v]}) if "api.pexels.com" in url else Antwort(inhalt=b"mp4daten")
    monkeypatch.setattr(stock.requests, "get", fake_get)
    r = stock.fuer_reel({"id": 3}, "wasser")
    assert r and r["id"] == 7 and open(r["pfad"], "rb").read() == b"mp4daten"
    stock.fuer_reel({"id": 3}, "wasser")                                  # zweites Mal aus dem Zwischenspeicher
    assert aufrufe.count("b") == 1
    monkeypatch.setattr(stock.requests, "get", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("kein Netz")))
    assert stock.fuer_reel({"id": 4}, "feuer") is None                    # Fehler -> gezeichnete Szene
    # Pixabay (Pexels gibt keine neuen Schluessel aus): Treffer werden umgebaut, Querformat wird spaeter zugeschnitten
    monkeypatch.delenv("PEXELS_API_KEY")
    monkeypatch.setenv("PIXABAY_API_KEY", "p")
    treffer = {"hits": [{"id": 9, "duration": 15, "pageURL": "pg", "videos": {
        "large": {"url": "L", "width": 1920, "height": 1080}, "small": {"url": "S", "width": 960, "height": 540}}}]}
    monkeypatch.setattr(stock.requests, "get", lambda url, **kw: Antwort(treffer) if "pixabay.com/api" in url else Antwort(inhalt=b"pb"))
    r = stock.fuer_reel({"id": 3}, "wasser")
    assert r and r["id"] == "pb9" and open(r["pfad"], "rb").read() == b"pb"


def test_hintergrund_link(monkeypatch, frische_db):
    import stock
    p = db.speichere_posts([{"art": "reel", "titel": "x", "sprache": "hu", "text": "Kos, ma valami új vár rád.",
                             "skript": {"hook": "Kos, ma valami új vár rád", "einblendungen": [], "szenen": [], "schluss": ""}}],
                           quelle="tagesplan", geplant_fuer=HEUTE)[0]
    aufrufe = []
    monkeypatch.setattr(stock, "waehle", lambda post, fw, *a, **k: aufrufe.append(1) or {"id": "pb9", "quelle": "https://pixabay.com/videos/x-9/",
                                                                              "link": "L", "hoehe": 1080, "thema": "Glut/Kerze"})
    r = client.get(f"/medien/{p['id']}/hintergrund", headers=AUTH).json()
    assert r["hintergrund"]["quelle"].startswith("https://pixabay.com") and r["plan"]["art"] == "video"
    # festgehalten: zweiter Aufruf sucht nicht neu, und der Plan steht im Post
    monkeypatch.setattr(stock, "waehle", lambda post, fw, *a, **k: None)
    r2 = client.get(f"/medien/{p['id']}/hintergrund", headers=AUTH).json()
    assert r2["plan"] == r["plan"] and len(aufrufe) == 1
    assert db.lade_post(p["id"])["meta"]["hintergrund"]["video"]["id"] == "pb9"
    # Fingerabdruck des Videos aendert sich durch das Merken nicht (sonst endloses Neu-Rendern)
    ohne = dict(p, meta={})
    assert paket._fingerabdruck(db.lade_post(p["id"]), "reel") == paket._fingerabdruck({**db.lade_post(p["id"]), "meta": {k: v for k, v in db.lade_post(p["id"])["meta"].items() if k != "hintergrund"}}, "reel")


def test_stock_jeden_tag_genau_ein_echtes_reel(monkeypatch):
    import stock
    from datetime import date as _d, timedelta as _td
    monkeypatch.setenv("PIXABAY_API_KEY", "p")
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.setenv("STOCK_ANTEIL", "0.5")
    erste = []
    for k in range(10):
        tag = (_d(2026, 11, 20) + _td(days=k)).isoformat()
        r1 = stock.soll_echt({"id": 1, "geplant_fuer": tag, "meta": {}})
        r2 = stock.soll_echt({"id": 2, "geplant_fuer": tag, "meta": {"reel_nr": 2}})
        assert r1 != r2                         # jeden Tag genau eines der beiden
        erste.append(r1)
    assert True in erste and False in erste     # abwechselnd das erste und das zweite
    monkeypatch.setenv("STOCK_ANTEIL", "1")
    assert stock.soll_echt({"id": 1, "geplant_fuer": "2026-11-20", "meta": {}})


def test_schlanke_anleitung_und_lektorat_mit_fakten(monkeypatch):
    """Neu aufgebaute, kurze Anleitung (Wahr > Logisch > Sprache > Verständlich > Positiv); das Lektorat kennt die Himmelsdaten."""
    assert len(tagesplan.SYSTEM_PROMPT) < 8000
    for wort in ("WAHR", "LOGISCH", "NATÜRLICHE SPRACHE", "VERSTÄNDLICH OHNE VORWISSEN", "Neugier-Lücke"):
        assert wort in tagesplan.SYSTEM_PROMPT
    gesehen = []
    monkeypatch.setattr(lektorat, "frage_json", lambda system, *a, **k: gesehen.append(system) or {"korrekturen": [], "posts": []})
    lektorat.pruefen([{"art": "post", "text": "Ma"}], "de", "Mond im Stier")
    assert gesehen and "Mond im Stier" in gesehen[0] and "LOGIC" in gesehen[0]


def test_fester_hook_bei_spiel_formaten(monkeypatch):
    """Stopp/Woche/Karte: der Hook wird hart gesetzt, auch wenn Claude oder das Lektorat ihn umformuliert."""
    from datetime import date as _d
    freitag = _d(2026, 11, 27)
    assert tagesplan.REEL2_FORMATE[freitag.weekday()] == "stopp"
    monkeypatch.setattr(tagesplan, "reel2_format", lambda tag: tagesplan.REEL2_FORMATE[tag.weekday()])
    p = {"art": "reel", "_reel_nr": 2, "titel": "x", "text": "Keresd meg a jegyed – ez szól neked ma estére\n\nKos: …",
         "skript": {"hook": "Keresd meg a jegyed – ez szól neked ma estére", "einblendungen": []}}
    tagesplan.fester_hook(p, "hu", freitag)
    assert p["skript"]["hook"] == p["titel"] == "Állj meg a csillagjegyednél"
    assert p["text"].startswith("Állj meg a csillagjegyednél\n\nKos")
    erstes = {"art": "reel", "titel": "Bak", "text": "Bak, ma …", "skript": {"hook": "Bak, ma …"}}
    tagesplan.fester_hook(erstes, "hu", freitag)
    assert erstes["skript"]["hook"] == "Bak, ma …"                          # erstes Reel bleibt frei


def test_rad_reel_behaelt_alle_zwoelf_zeichen():
    """30.11.: Zusaetzliche Zeilen (Titel, Frage) drueckten im Rad die Fische hinten aus dem Video."""
    import reel
    z = ["Kos: Bátorság", "Bika: Nyugalom", "Ikrek: Kíváncsiság", "Rák: Otthon", "Oroszlán: Fény", "Szűz: Rend",
         "Mérleg: Harmónia", "Skorpió: Őszinteség", "Nyilas: Kaland", "Bak: Kitartás", "Vízöntő: Újragondolás",
         "Halak: Megérzés"]
    p = {"meta": {"reel_nr": 2, "reel_format": "woche"},
         "skript": {"hook": "A heted egy szóban", "einblendungen": ["A heted egy szóban – 4. rész"] + z + ["Passzol? Írd meg"]}}
    zeilen, _ = reel.texte(p)
    assert zeilen == ["A heted egy szóban"] + z + ["Passzol? Írd meg"]       # v2: eine Abschlusszeile nach den 12


def test_stock_nimmt_mittlere_datei_und_lenkt_grosse_um(monkeypatch):
    """30.11.: 4K-Datei (_large, >60 MB) brach den Download ab -> Reel zeigte gezeichnete Szene statt Pixabay-Video."""
    import stock
    v = {"video_files": [{"link": "a_large.mp4", "width": 3840, "height": 2160},
                         {"link": "a_medium.mp4", "width": 1920, "height": 1080},
                         {"link": "a_small.mp4", "width": 1280, "height": 720}]}
    assert stock.beste_datei(v)["link"] == "a_medium.mp4"
    versuche = []
    monkeypatch.setattr(stock, "_laden", lambda w: versuche.append(w["link"]) or ("/x.mp4" if "_medium" in w["link"] else None))
    assert stock.datei({"id": "1", "link": "https://cdn.pixabay.com/v_large.mp4", "hoehe": 2160}) == "/x.mp4"
    assert versuche == ["https://cdn.pixabay.com/v_medium.mp4"]


def test_facebook_selbst_hochgeladene_reels_zaehlen(monkeypatch, frische_db):
    """05.12.: Reels mit „Lade ich selbst hoch“ hatten keine Zahlen -> Erreicht flach. Jetzt werden die Reels der Seite
    ueber den Text zugeordnet (dann normal gemessen); fremde Reels zaehlen bei Facebook mit."""
    import meta
    cockpit.leeren()
    monkeypatch.delenv("AGENT_STATS_TOKEN", raising=False)
    tag = HEUTE - timedelta(days=1)
    reel = db.speichere_posts([{"art": "reel", "titel": "A Skorpió titka ma este", "text": "A Skorpió titka ma este\nx"}],
                              quelle="tagesplan", geplant_fuer=tag, meta={"thema": "Ritual"})[0]
    db.setze_einstellung("meta_facebook", {"seite_id": "555", "token": "t", "name": "Soraya"})
    um = datetime.combine(tag, _time(19), tzinfo=himmel.WIEN).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+0000")
    reels = [{"id": "901", "description": "✨ A Skorpió titka ma este 🦂\n\nMelyik jegy vagy? #asztrologia", "created_time": um,
              "permalink_url": "/reel/901"},
             {"id": "902", "description": "Saját videó", "created_time": um}]
    monkeypatch.setattr(meta, "facebook_seiten_reels", lambda limit=60: reels)
    monkeypatch.setattr(meta, "facebook_reel_zahlen", lambda vid: {"aufrufe": 500, "reaktionen": 7, "kommentare": 1, "geteilt": 0})
    gemessen = []

    def fake_reaktionen(eintraege):
        gemessen.append([e["extern_id"] for e in eintraege])
        return [{"post_id": e["post_id"], "art": "reel", "reaktionen": 40, "kommentare": 5, "geteilt": 2,
                 "reichweite": 12000} for e in eintraege]

    monkeypatch.setattr(meta, "facebook_reaktionen", fake_reaktionen)
    r = posten.facebook_reels_abgleichen()
    assert r == {"gefunden": 2, "zugeordnet": 1} and gemessen == [["901"]]
    g = db.lade_gemerkte_zahlen("facebook", datetime.now(himmel.WIEN) - timedelta(days=14))
    assert [(x["post_id"], x["extern_id"], x["reichweite"]) for x in g] == [(reel["id"], "901", 12000)]
    assert g[0]["url"] == "https://www.facebook.com/reel/901"
    # zweiter Lauf: nichts doppelt
    assert posten.facebook_reels_abgleichen()["zugeordnet"] == 0
    d = client.get("/wirkung/cockpit?tage=7", headers=AUTH).json()
    k = {x["schluessel"]: x for x in d["kpis"]}
    assert k["erreicht"]["wert"] == 12000 + 500 and k["reaktionen"]["wert"] == (40 + 5 + 2) + 8
    pv = {z["plattform"]: z for z in d["analyse"]["plattformen"]["zeilen"]}
    assert pv["facebook"]["videos_extra"] == 1 and pv["facebook"]["erreicht"] == 12500
    assert {x["datum"]: x for x in d["analyse"]["plattform_tage"]}[tag.isoformat()]["facebook"] == 12500


def test_facebook_reel_zuordnung_nur_passender_tag():
    p = {"id": 1, "titel": "A Skorpió titka ma este", "text": "", "geplant_fuer": date(2026, 11, 20)}
    v = {"id": "9", "description": "A Skorpió titka ma este", "created_time": "2026-12-01T18:00:00+0000"}
    assert posten.fb_reels_zuordnen([p], [v]) == {}
    assert posten.fb_reels_zuordnen([p], [{**v, "created_time": "2026-11-20T18:00:00+0000"}]) == {"9": 1}


ASTRO_INFO = {"datum": "2026-12-10", "sprache": "hu", "mond_phase": "Újhold", "beleuchtung": 1, "mond_zeichen": "Bak",
              "ereignisse": {"tag": "2026-12-10",
                             "aspekte": [{"a": "Venus", "b": "Mars", "aspect": "sextile", "orb": 0.9, "exakt": "2026-12-12T10:14+01:00"}],
                             "mond_aspekte": [{"a": "Moon", "b": "Mars", "aspect": "trine", "exakt": "2026-12-10T14:39+01:00"}],
                             "phasen": [{"phase": "new_moon", "exakt": "2026-12-09T01:51+01:00", "zeichen": "Sag", "sonne": "Sag"},
                                        {"phase": "full_moon", "exakt": "2026-12-24T02:28+01:00", "zeichen": "Can", "sonne": "Sag"}],
                             "ingress": [], "stationen": []}}


def test_astro_pruefung_erfundene_winkel_und_mondphasen():
    """09.12.: Erfundene Winkel („Mars és Jupiter összefog“), „ma újhold van“ am Tag danach, „ritka“ beim Mond."""
    import astro_pruefung as a
    b = lambda t: a.befunde({"art": "post", "text": t}, ASTRO_INFO, "hu")      # noqa: E731
    assert b("Ma a Mars és a Jupiter összefog.") and b("Ma a Mars és a Jupiter összefog.")[0].startswith(a.ASTRO)
    assert b("A Vénusz és a Mars ma találkozik az égen.")                  # Sextil, kein Treffen
    assert not b("A Vénusz, a szerelem bolygója, harmonikus kapcsolatba kerül a Marssal.")
    assert not b("A Hold ma délután harmonikus kapcsolatba kerül a Marssal.")
    assert b("Ma újhold van a Bakban.") and not b("Tegnap hajnalban újhold született a Nyilasban.")
    assert b("Ez a telihold ritka ajándék.") and b("Holnap telihold lesz.")
    assert not b("A Holdad ma a Vénuszoddal harmonikus.")                  # Geburtsplaneten: nicht pruefbar
    assert not b("A nap végén harmonikus csend jön.")                       # „nap“ = Tag
    assert a.befunde({"text": "Ma újhold van."}, {**ASTRO_INFO, "ereignisse": None}, "hu") == []
    import tagesplan
    assert tagesplan.hart(b("Ma a Mars és a Jupiter összefog."))


def test_himmelsdaten_block_und_ehrliche_mondphase():
    import himmel
    text = himmel.als_text({**ASTRO_INFO, "datum_text": "2026. december 10.", "sonne_zeichen": "Nyilas", "neumond": None,
                            "vollmond": None, "ruecklaeufig": [], "bald_ruecklaeufig": [], "planeten": [], "winkel": []})
    assert "HIMMELSDATEN" in text and "Erwähne NUR Ereignisse" in text
    assert "kein Neumond mehr – der Neumond war GESTERN um 01:51" in text and "Mond: Újhold" not in text
    assert "Vénusz Sextil (harmonisch) Mars – exakt übermorgen 10:14" in text and "Bak → Szaturnusz" in text


def test_stil_pruefung_und_feinschliff():
    """Auftrag 09.12.: Floskeln, Koeder, Zahl im Hook, Doppel-Suffix; Gedankenstrich, „…”, Monate klein, passzol."""
    import stil_pruefung as s
    b = s.befunde({"art": "reel", "skript": {"hook": "Rák, ma 3 dolog vár rád", "einblendungen": ["a", "b", "c"]},
                   "text": "Írj egy 🌙-t, ha érzed. Nézz ki az ablakon. Ma egy apró öröm vár."}, "hu")
    assert len(b) == 4 and all(x.startswith("Stil") for x in b)
    assert s.befunde({"art": "reel", "skript": {"hook": "Rák, ma 3 dolog vár rád", "einblendungen": ["1. a", "2. b", "3. c"]},
                      "text": "Passzol hozzád? Írd meg 👇"}, "hu") == []
    assert s.befunde({"art": "reel", "skript": {"hook": "Rák", "einblendungen": ["a", "b"]}}, "hu")      # nicht 3
    assert s.befunde({"art": "reel", "_reel_nr": 2, "skript": {"hook": "Kos, Bika, Rák: x", "einblendungen": ["a"] * 12}}, "hu") == []
    assert s.befunde({"text": "Írd le egy tervet. Aszcendensededdel."}, "hu")
    p = s.feinschliff({"text": 'Ez "jó" - mondta. December 9-én passol, egy kicsit több.', "skript": {"hook": "A - B"}}, "hu")
    assert p["text"] == "Ez „jó” – mondta. december 9-én passzol, egy kicsivel több." or p["text"] == "Ez „jó” – mondta. December 9-én passzol, egy kicsivel több."
    assert s.feinschliff({"text": "Ma, December 9-én."}, "hu")["text"] == "Ma, december 9-én." and p["skript"]["hook"] == "A – B"


def test_themen_pool_und_sperre():
    import themen
    assert themen.idee(date(2026, 12, 21))["key"] == "teli_napforduló"            # fester Anlass zuerst
    assert themen.idee(date(2026, 12, 24), {"datum": "2026-12-24", "ereignisse": {"phasen": [
        {"phase": "full_moon", "exakt": "2026-12-24T02:28+01:00"}]}})["key"] == "telihold_szenteste"
    i = themen.idee(date(2026, 12, 14))
    assert i and themen.idee(date(2026, 12, 14), None, {i["key"]})["key"] != i["key"]
    frueher = themen.frueher_tipps([{"geplant_fuer": date(2026, 12, 10), "text": "Írj ma valakinek egy üzenetet."},
                                    {"geplant_fuer": date(2026, 12, 5), "text": "Gyújts egy gyertyát."}], date(2026, 12, 12))
    assert set(frueher) == {"nachricht_schreiben"}                                 # 7 Tage vorher zaehlt nicht mehr
    assert themen.befunde({"text": "Küldj egy üzenetet annak, aki hiányzik."}, frueher)[0].startswith("Stil: Thema wiederholt")
    assert themen.befunde({"text": "Gyújts gyertyát."}, frueher) == []


def test_hashtags_soraya_und_cta_jeden_zweiten_tag():
    q = {"id": 1, "art": "post", "sprache": "hu", "titel": "Rák, egyet kivéve", "text": "Rák, egyet kivéve.\n\nx",
         "hashtags": "#tiktokmagyarorszag #holdfázis #horoszkóp #rák", "meta": {"thema": "Ritual"}}
    tags = posten.seo_tags(q, "facebook")
    assert "#soraya" in tags and 3 <= len(tags) <= 5 and not any("tiktok" in t or "holdfázis" in t for t in tags)
    assert "#holdfázis" in posten.seo_tags({**q, "text": "Ma telihold van.\n\nx"}, "facebook")
    tage = [date(2026, 12, d) for d in range(10, 16)]
    assert sum(tagesplan.cta_heute(t) for t in tage) == 2          # v2: nur jeden dritten Tag
    assert "Regisztráció" in tagesplan.cta_regel("hu", next(t for t in tage if tagesplan.cta_heute(t)))
    from redaktion import kommentar_frage
    assert all("jegy" not in kommentar_frage("hu", str(k), 0, ein_zeichen=True) for k in range(30))


def test_probelauf_speichert_nichts(monkeypatch, frische_db):
    import probelauf
    monkeypatch.setattr(tagesplan, "schreibe_posts", lambda info, sprache, *a, **k: [
        {"art": "reel", "titel": "Rák", "text": "Rák, te mindenkinek megérzed a szívét. Egyet kivéve.\n\nTe mit adsz túl olcsón?",
         "skript": {"hook": "Rák, te mindenkinek megérzed a szívét.", "einblendungen": ["1", "2", "a sajátodat"]},
         "hashtags": "#rák", "_thema": "Ritual", "_pruefung": [], "_themen_idee": "x"}])
    vorher = len(db.lade_posts(200))
    probelauf._lauf(2, "hu", HEUTE + timedelta(days=1))
    assert probelauf.STAND["status"] == "fertig" and len(probelauf.STAND["zeilen"]) == 2 and len(db.lade_posts(200)) == vorher
    z = probelauf.STAND["zeilen"][0]
    assert z["zeichen"] == "Rák" and z["fb_laenge"] <= 200 and "#soraya" in z["fb"]
    seite = client.get("/tagesplan/probe", headers=AUTH).text
    assert "Testlauf Tagesplan" in seite and "Rák, te mindenkinek" in seite


def test_nur_ein_reel_neu_schreiben(monkeypatch, frische_db):
    """09.12.: das Morgen-Reel bleibt, nur das Nachmittag-Reel wird mit den neuen Regeln neu geschrieben."""
    morgen, nachmittag = db.speichere_posts(
        [{"art": "reel", "titel": "Rák", "text": "Rák, te mindenkinek megérzed a szívét.\n\nx", "sprache": "hu",
          "skript": {"hook": "Rák, te mindenkinek megérzed a szívét.", "einblendungen": ["a", "b", "c"]}},
         {"art": "reel", "titel": "Ma három jegy", "text": "Ma három jegy kap egy apró örömöt.\n\nx", "sprache": "hu",
          "skript": {"hook": "Ma három jegy kap", "einblendungen": ["a", "b", "c"]}}],
        quelle="himmel", geplant_fuer=HEUTE + timedelta(days=1))
    db.setze_meta(nachmittag["id"], "reel_nr", 2)
    neu = {"art": "reel", "platform": "tiktok", "titel": "Ikrek, Bak, Halak", "untertitel": "U",
           "text": "Ikrek, Bak, Halak: ma egy hívás mindent megváltoztat\n\nTe kit hívnál fel szívesen?",
           "hashtags": ["#horoszkóp"], "bild_punkte": [], "folien": [], "motiv": "",
           "skript": {"hook": "Ikrek, Bak, Halak: ma egy hívás mindent megváltoztat", "szenen": [],
                      "einblendungen": ["Ikrek: a", "Bak: b", "Halak: c"], "schluss": "S"}}
    monkeypatch.setattr(tagesplan, "frage_json", lambda system, frage, schema, **k: {"post": neu})
    monkeypatch.setattr(tagesplan.lektorat, "pruefen", lambda posts, sprache, fakten="": False)
    r = client.post(f"/content/{nachmittag['id']}/neu", headers=AUTH).json()
    assert r["status"] in ("laeuft", "fertig")
    for _ in range(100):
        if tagesplan.NEU_STAND[nachmittag["id"]]["status"] != "laeuft":
            break
        time.sleep(0.05)
    assert tagesplan.NEU_STAND[nachmittag["id"]] == {"status": "fertig"}
    assert db.lade_post(nachmittag["id"])["skript"]["hook"].startswith("Ikrek, Bak, Halak")
    assert db.lade_post(morgen["id"])["skript"]["hook"] == "Rák, te mindenkinek megérzed a szívét."   # bleibt


def test_stock_video_jahreszeit_und_alle_reels(monkeypatch):
    """13.12. (Wunsch Attila): alle Reels mit echtem Video, Suchbegriffe passend zur Jahreszeit."""
    import stock
    monkeypatch.setenv("PIXABAY_API_KEY", "x")
    monkeypatch.delenv("STOCK_ANTEIL", raising=False)
    gesucht = []
    monkeypatch.setattr(stock, "suche", lambda b, timeout=15: gesucht.append(b) or [
        {"id": 7, "url": "u", "video_files": [{"link": "a_medium.mp4", "width": 1920, "height": 1080}]}])
    for nr in (1, 2):
        w = stock.waehle({"id": 4, "geplant_fuer": "2026-12-14", "meta": {"reel_nr": nr}}, "amethyst")
        assert w and "Winter" in w["thema"]
    assert all(b in stock.SAISON_SUCHEN["winter"]["amethyst"] for b in gesucht)
    assert "Sommer" in stock.waehle({"id": 4, "geplant_fuer": "2027-07-01"}, "erde")["thema"]
    assert gesucht[-1] in stock.SAISON_SUCHEN["sommer"]["erde"]
    assert stock.saison({"geplant_fuer": "2027-04-02"}) == "fruehling" and stock.saison({"geplant_fuer": "2026-10-02"}) == "herbst"


def test_anderes_video_und_keine_doppelten(monkeypatch, frische_db):
    """15.12. (Wunsch Attila): zwei Reels hatten dasselbe Video; im Content Studio ein anderes Video wählen können."""
    import stock
    monkeypatch.setenv("PIXABAY_API_KEY", "x")
    monkeypatch.delenv("STOCK_ANTEIL", raising=False)
    treffer = [{"id": i, "url": f"https://pixabay.com/videos/{i}", "video_files": [{"link": f"v{i}_medium.mp4", "width": 1920, "height": 1080}]}
               for i in (101, 102, 103)]
    monkeypatch.setattr(stock, "suche", lambda b, timeout=15: list(treffer))
    tag = HEUTE + timedelta(days=1)
    a, b = db.speichere_posts([{"art": "reel", "titel": "Kos", "text": "Kos, ma.", "sprache": "hu",
                                "skript": {"hook": "Kos, ma", "einblendungen": ["a"]}}] * 2, quelle="himmel", geplant_fuer=tag)
    pa = reel.hintergrund_merken(db.lade_post(a["id"]))
    pb = reel.hintergrund_merken(db.lade_post(b["id"]))
    assert pa["art"] == pb["art"] == "video" and pa["video"]["id"] != pb["video"]["id"]          # nie dasselbe Video
    db.speichere_medium(a["id"], "reel", "fp", "video/mp4", b"alt")
    r = client.post(f"/medien/{a['id']}/anderes-video", headers=AUTH).json()["plan"]
    assert r["video"]["id"] not in (pa["video"]["id"], pb["video"]["id"])                       # das dritte Video
    assert db.lade_post(a["id"])["meta"]["hintergrund"]["video"]["id"] == r["video"]["id"]
    assert db.lade_medium(a["id"], "reel", "fp") is None                                          # wird neu erstellt
    # alle schon benutzt -> verständliche Meldung statt Fehler
    assert client.post(f"/medien/{a['id']}/anderes-video", headers=AUTH).status_code == 503


def test_abo_numerologie_und_faellig(monkeypatch):
    """16.12. (Wunsch Attila): Abo-Beiträge – Zahlen fest im Code, fällige Formate je Tag."""
    import abo
    assert abo.jahreszahl(2027) == 11 and abo.jahreszahl(2026) == 1
    assert abo.monatszahl(2027, 1) == 3 and abo.monatszahl(2027, 9) == 11 and abo.monatszahl(2027, 8) == 1
    assert abo.reduziere(29) == 11 and abo.reduziere(29, meister=False) == 2
    monkeypatch.setattr(abo, "_phase_heute", lambda tag: None)
    assert [f["format"] for f in abo.faellig(date(2026, 12, 20))] == ["woche"]          # Sonntag
    assert [f["format"] for f in abo.faellig(date(2027, 1, 1))] == ["monat"]
    assert abo.faellig(date(2026, 12, 16)) == []
    monkeypatch.setattr(abo, "_phase_heute", lambda tag: "full_moon")
    assert abo.faellig(date(2026, 12, 16))[0]["grund"] == "Heute ist Telihold"



def test_abo_schreiben_nicht_im_plan_und_nie_gepostet(monkeypatch, frische_db):
    import abo
    gefragt = []
    monkeypatch.setattr(abo, "frage_json", lambda system, frage, schema, **k: gefragt.append(frage) or {
        "titel": "Heti horoszkóp", "untertitel": "Csak nektek", "text": "Kos – szép hét.\n\nKöszönöm!",
        "hashtags": ["#horoszkop", "#heti"]})
    monkeypatch.setattr(abo.lektorat, "frage_json", lambda *a, **k: {"korrekturen": []})
    p = abo.schreiben("monat", date(2027, 1, 1))
    assert p["quelle"] == "abo" and p["geplant_fuer"] is None
    assert p["meta"]["etikett"] == "Csak előfizetőknek" and p["meta"]["abo_format"] == "monat"
    assert "#soraya" in p["hashtags"]
    assert "universelle Zahl dieses Monats ist 3" in gefragt[0] and "Meisterzahl" in gefragt[0]
    # nicht im Plan, nicht in /content, aber im Abo-Bereich
    alle = client.get("/content", headers=AUTH).json()["posts"]
    assert p["id"] not in [x["id"] for x in alle]
    d = client.get("/abo", headers=AUTH).json()
    assert [x["id"] for x in d["beitraege"]] == [p["id"]] and "vorteile" in d["texte"]
    # Eingabe Pflicht bei Traum/Frage
    r = client.post("/abo", json={"format": "traum", "eingabe": "kurz"}, headers=AUTH)
    assert r.status_code == 400
    # Bild mit Etikett lässt sich erstellen
    assert client.get(f"/medien/{p['id']}/bild?format=feed", headers=AUTH).status_code == 200
    with pytest.raises(ValueError):
        tagesplan.neu_schreiben(p["id"])


def test_keine_ki_videos(monkeypatch):
    """16.12.: Facebook stufte ein Reel als „realistische KI-Inhalte ohne Label“ ein – KI-Videos von Pixabay aussortieren."""
    import stock, reel
    assert stock.ist_ki_treffer({"tags": "galaxy, ai generated, space"})
    assert stock.ist_ki_treffer({"tags": "AI, stars"})
    assert not stock.ist_ki_treffer({"tags": "snow, forest, winter, rain"})
    class Antwort:
        def __init__(self, d): self.d = d
        def raise_for_status(self): pass
        def json(self): return self.d
    monkeypatch.setattr(stock, "pixabay_schluessel", lambda: "k")
    monkeypatch.setattr(stock, "schluessel", lambda: "")
    monkeypatch.setattr(stock.requests, "get", lambda url, params=None, timeout=None: Antwort({"hits": [
        {"id": 1, "duration": 12, "tags": "galaxy, ai generated", "pageURL": "u1", "videos": {"medium": {"url": "a", "width": 1920, "height": 1080}}},
        {"id": 2, "duration": 12, "tags": "snow, forest", "pageURL": "u2", "videos": {"medium": {"url": "b", "width": 1920, "height": 1080}}}]}))
    assert [v["id"] for v in stock.suche("snow")] == ["pb2"]
    # alter Plan (v3): echtes Video bleibt, KI-Video wird neu gewählt
    alt = {"art": "video", "v": 3, "welt": "wasser", "video": {"id": "pb2"}}
    monkeypatch.setattr(stock, "ist_ki", lambda vid, **k: vid == "pb1")
    assert reel.hintergrund_plan({"id": 5, "art": "reel", "meta": {"hintergrund": alt}})["video"]["id"] == "pb2"
    p = reel.hintergrund_plan({"id": 5, "art": "reel", "meta": {"hintergrund": {**alt, "video": {"id": "pb1"}}}})
    assert p["v"] == reel.PLAN_V and (p.get("video") or {}).get("id") != "pb1"


def test_video_nach_anderes_video_wird_neu_erstellt(monkeypatch):
    """16.12.: nach „Anderes Video“ meldete der Dialog „fertig“, das Video war aber verworfen → Download lieferte video.json (404)."""
    post = {"id": 4711, "art": "reel", "titel": "T", "meta": {}}
    monkeypatch.setattr(paket, "hole_video", lambda p: None)
    paket._VIDEOS[4711] = {"status": "fertig", "start": 0, "fingerabdruck": paket._fingerabdruck(post, "reel")}
    assert paket.video_stand(post)["status"] == "keiner"
    gestartet = []
    monkeypatch.setattr(paket, "_rendere_video", lambda p: gestartet.append(p["id"]))
    paket.video_anfordern(post)
    import time as _t
    _t.sleep(0.3)
    assert gestartet == [4711]                 # wird neu erstellt
    paket._VIDEOS.pop(4711, None)
def test_wochen_rad_jedes_zeichen_lesbar_lang():
    zeilen = ["A heted egy szóban"] + [f"Kos: Szó{i}" for i in range(12)]
    plan, _, _ = reel.zeitplan(zeilen, je_zeile=reel.WOCHE_JE_ZEICHEN)
    assert all(abs((b - a) - reel.WOCHE_JE_ZEICHEN) < 1e-6 for a, b in plan[1:])   # jedes Zeichen gleich lang
    schnell, _, _ = reel.zeitplan(zeilen, kurz=True)
    assert plan[-1][1] > schnell[-1][1]                                             # langsamer als das Stopp-Spiel


# ---------------------------------------------------------------- Content Studio v2 (18.12.2026)
def test_v2_sternstand_referenzdaten():
    """Nachgerechnet mit Swiss Ephemeris (Moshier), Ortszeit Budapest -- die Daten aus dem Auftrag."""
    import ephemeris
    von = ephemeris.lokal(date(2026, 12, 8), "00:00")
    e = ephemeris.ereignisse(von, von + timedelta(days=18))

    def wann(pred):
        return next(x["zeit"] for x in e if pred(x))
    assert wann(lambda x: x["art"] == "phase" and x["text"] == "Neumond").strftime("%d.%m. %H") == "09.12. 01"
    assert wann(lambda x: x["art"] == "station" and x["planet"] == "Neptune").strftime("%d.%m. %H") == "12.12. 23"
    jup = next(x for x in e if x["art"] == "station" and x["planet"] == "Jupiter")
    assert jup["zeit"].strftime("%d.%m. %H") == "13.12. 01" and jup["richtung"] == "rückläufig" and jup["zeichen"] == "Leo"
    assert wann(lambda x: x["art"] == "phase" and "Erstes Viertel" in x["text"]).strftime("%d.%m. %H:%M") == "17.12. 06:42"
    widder = wann(lambda x: x["art"] == "ingress" and x["planet"] == "Moon" and x["zeichen"] == "Ari")
    assert widder.strftime("%d.%m.") == "17.12." and 15 <= widder.hour <= 16
    assert wann(lambda x: x["art"] == "mond_konj" and x["planet"] == "Saturn").strftime("%d.%m. %H:%M") == "18.12. 06:20"
    sonne = wann(lambda x: x["art"] == "ingress" and x["planet"] == "Sun")
    assert sonne.strftime("%d.%m. %H") == "21.12. 21"
    assert wann(lambda x: x["art"] == "phase" and x["text"] == "Vollmond").strftime("%d.%m.") == "24.12."
    # Mondzeichen zur Uhrzeit: 17.12. morgens noch Fische, abends Widder
    assert ephemeris.stand(ephemeris.lokal(date(2026, 12, 17), "09:00"))["Moon"]["zeichen"] == "Pis"
    assert ephemeris.stand(ephemeris.lokal(date(2026, 12, 17), "19:00"))["Moon"]["zeichen"] == "Ari"
    assert all(a["orb"] <= (8 if "Moon" in (a["a"], a["b"]) else 6) for a in ephemeris.aspekte(widder))
    t = ephemeris.text({"reel": ephemeris.lokal(date(2026, 12, 21), "05:00")}, "hu")
    assert "STERNSTAND ZUR VERÖFFENTLICHUNG" in t and "Mond in" in t and "Nap wechselt in Bak" in t


def test_v2_sternstand_pruefung():
    import ephemeris
    dt = ephemeris.lokal(date(2026, 12, 22), "12:00")
    mond = ephemeris._z(ephemeris.stand(dt)["Moon"]["zeichen"], "hu")
    falsch = "Skorpió" if mond != "Skorpió" else "Kos"
    p = {"art": "post", "text": f"Halak, a Hold ma a {falsch}ban jár."}
    assert any("steht der Mond in" in b for b in ephemeris.befunde(p, dt, "hu"))
    p = {"art": "post", "text": f"Halak, a Hold, a szíved csillaga, ma a {falsch}ban jár."}      # Einschub mit Kommas
    assert any("steht der Mond in" in b for b in ephemeris.befunde(p, dt, "hu"))
    p = {"art": "post", "text": "Halak, a Hold, a legközelebbi bolygó ma veled van."}
    assert any("kein Planet" in b for b in ephemeris.befunde(p, dt, "hu"))
    assert ephemeris.befunde({"art": "post", "text": "Halak, ma jó napod lesz."}, dt, "hu") == []
    assert ephemeris.befunde(p, dt, "de") == []


def test_v2_hagyomany():
    import hagyomany
    z = hagyomany.zuteilung(date(2026, 12, 21))
    werte = [v["key"] for v in z.values()]
    assert len(werte) == len(set(werte)) == 4                                # jedes nur einmal am Tag
    assert "Szent Tamás" in hagyomany.text(date(2026, 12, 21)) or "Tamás" in str(z)
    gut = {"art": "post", "text": "Bak, „Lassan járj, tovább érsz” – ma különösen igaz.", "hashtags": "#soraya #bak #horoszkóp #asztrológia"}
    assert hagyomany.befunde(gut, "hu") == []
    assert any("keine ungarische Tradition" in b for b in hagyomany.befunde({"art": "post", "text": "Bak, szép nap."}, "hu"))
    assert any("zu wenig bekannt" in b for b in hagyomany.befunde({"art": "post", "text": "Bak, A jó szó fél egészség."}, "hu"))
    assert any("kein Sprichwort aus der Liste" in b for b in hagyomany.befunde(
        {"art": "post", "text": "Bak, van egy régi magyar mondás: „A hegy sosem siet”."}, "hu"))
    brauch = {"art": "post", "text": "Bak, a Luca-napi búza már zöldell.", "hashtags": "#soraya #bak #luca #horoszkóp"}
    assert any("#hagyomány" in b for b in hagyomany.befunde(brauch, "hu"))
    assert hagyomany.tages_befunde([gut, dict(gut)]) == {1: [hagyomany.tages_befunde([gut, dict(gut)])[1][0]]}
    assert hagyomany.befunde({"art": "story", "text": "x"}, "hu") == [] and hagyomany.befunde(gut, "de") == []


def _v2_reel(**kw):
    p = {"art": "reel", "titel": "Az alma, amely hazavezet", "untertitel": "Egy régi karácsonyi szokás",
         "text": "Rák, tudtad, hogy egyetlen alma hazavezethet?\n\nRégen …\n\nNálatok melyik családi szokás a legkedvesebb?",
         "hashtags": ["#soraya", "#rák", "#hagyomány", "#karácsony"],
         "skript": {"hook": "Rák, tudtad, hogy egyetlen alma hazavezethet?",
                    "einblendungen": ["Régen karácsonykor egy almát annyi szeletre vágtak, ahányan a családban voltak",
                                      "Aki evett belőle, úgy hitték, bárhol jár, mindig hazatalál",
                                      "Rák, ma a Hold is veled van – a szíved is hazatalál ✨"]},
         "fb_beschreibung": "Rák, egy régi karácsonyi szokás szerint egyetlen alma is hazavezethet. Tudod, hogyan? 🍎 "
                            "#soraya #rák #hagyomány #karácsony",
         "musik_tipp": "christmas magic"}
    p.update(kw)
    return p


def test_v2_format_beispiel_aus_dem_auftrag_ist_sauber():
    import format_pruefung as fp
    p = _v2_reel()
    b = fp.befunde(p, "hu", None, False)
    assert not tagesplan.hart(b) and len(p["fb_beschreibung"]) <= 200           # „hazatalál“-Echo nur als Hinweis
    import hagyomany
    assert hagyomany.befunde(p, "hu") == []


def test_v2_format_befunde():
    import format_pruefung as fp
    b = lambda **kw: " | ".join(fp.befunde(_v2_reel(**kw), "hu", None, False))     # noqa: E731
    assert "FB-Beschreibung hat 2" in b(fb_beschreibung="Rák, " + "x" * 200 + " #soraya #rák #hold")
    assert "ohne #soraya" in b(fb_beschreibung="Rák, szép. #rák #hold #ég")
    assert "Hashtags – 3 bis 5" in b(hashtags=["#soraya", "#rák"])
    assert "nennt kein Sternzeichen" in b(skript={**_v2_reel()["skript"], "hook": "Van egy barátnőd, aki mindig ott van?"})
    assert "barátnő" in b(text="Rák, a barátnőd ma hív.\n\nKi az?")
    assert "Köder" in b(text="Rák, ez neked szól.\n\nJelöld meg a barátodat!")
    assert "Köder" in b(text="Rák, igaz?\n\nÍrd meg: ✅ vagy ❌")
    assert "Köder" in b(text="Rák, igaz?\n\nOszd meg, ha egyetértesz!")
    assert "Einblendungen – genau 3" in b(skript={**_v2_reel()["skript"], "einblendungen": ["Rák: egy", "kettő"]})
    assert "Musik-Tipp fehlt" in b(musik_tipp="")
    assert "Link" in b(text="Rák, nézd meg: www.soraya.hu")
    app = "Hogy a te jegyed mit árul el, azt a Soraya appban megnézheted. Ingyenes: regisztrálj …"
    post = {**_v2_reel(text="Rák, egyet kivéve…\n\n" + app), "art": "post"}
    assert any("App-Hinweis heute nicht" in x for x in fp.befunde(post, "hu", None, False))
    assert not any("App-Hinweis" in x for x in fp.befunde(post, "hu", None, True))
    # 12-Zeichen-Reel: 12 + Abschlusszeile, keine gleichen Satzanfaenge
    zw = [f"{z}: {w} ma" for z, w in zip(fp.ZEICHEN_HU, ["Lépj", "Pihenj", "Kérdezz", "Ölelj", "Ragyogj", "Rendezz",
                                                          "Válassz", "Mondd", "Indulj", "Építs", "Álmodj", "Érezz"])]
    stopp = _v2_reel(skript={"hook": "Állj meg a csillagjegyednél", "einblendungen": zw}, _reel_nr=2)
    assert any("13 Zeilen" in x for x in fp.befunde(stopp, "hu", "stopp", False))
    stopp["skript"]["einblendungen"] = zw + ["Melyik üzenet talált a szívedbe? ✨"]
    assert not any("13 Zeilen" in x or "Satzanfang" in x for x in fp.befunde(stopp, "hu", "stopp", False))
    stopp["skript"]["einblendungen"] = [zw[0].replace("Lépj", "Pihenj")] + zw[1:] + ["Melyik üzenet talált a szívedbe? ✨"]
    assert any("beginnen mehrere Zeichen gleich" in x for x in fp.befunde(stopp, "hu", "stopp", False))


def test_v2_fb_reparieren():
    import format_pruefung as fp
    p = {"fb_beschreibung": "Rák, egy alma hazavezet. " + "x" * 120 + " #rák #hagyomány #karácsony #advent #tél #ünnep"}
    assert fp.fb_reparieren(p)
    assert len(p["fb_beschreibung"]) <= 200 and "#soraya" in p["fb_beschreibung"]
    assert 3 <= len(fp._HASHTAG.findall(p["fb_beschreibung"])) <= 5


def test_v2_tages_befunde():
    import format_pruefung as fp
    a = _v2_reel()
    b = _v2_reel(text="Rák, az éjszaka valamit üzent neked…\n\nMás.\n\nNálatok melyik családi szokás a legkedvesebb?",
                 skript={"hook": "Rák, az éjszaka valamit üzent neked…", "einblendungen": ["Egy", "Kettő", "Három"]})
    out = fp.tages_befunde([a, b], "hu")
    texte = " | ".join(out.get(1, []))
    assert "Hauptzeichen" in texte and "Schlussfrage" in texte and 0 not in out
    assert fp.zeichen_in("Kosok, Bikák és a Halaknak szóló üzenet; haladj tovább") == ["Kos", "Bika", "Halak"]


def test_v2_schema_und_meta(frische_db):
    item = tagesplan.SCHEMA["properties"]["posts"]["items"]
    assert {"fb_beschreibung", "musik_tipp"} <= set(item["required"])
    tagesplan.erstelle("de")
    reel_ = next(p for p in db.lade_posts(von=HEUTE, bis=HEUTE) if p["art"] == "reel")
    assert reel_["meta"]["musik_tipp"] == "calm piano" and "#soraya" in reel_["meta"]["fb_beschreibung"]
    r = client.patch(f"/content/{reel_['id']}", json={"fb_beschreibung": "Neu #soraya #a #b", "musik_tipp": "winter tale"},
                     headers=AUTH).json()["post"]
    assert r["meta"]["fb_beschreibung"] == "Neu #soraya #a #b" and r["meta"]["musik_tipp"] == "winter tale"
    assert tagesplan.hart(["Format: FB-Beschreibung fehlt"])


def test_v2_ungarischer_auftrag_hat_sternstand_und_tradition(monkeypatch):
    monkeypatch.setattr(tagesplan, "_posten_zeiten", lambda: {"story": "09:00", "post": "12:00", "reel": "05:00", "reel2": "16:00"})
    info = himmel.aufbereiten(SKY, date(2026, 12, 21), "hu")
    a = tagesplan._auftrag(info, "hu", [])
    assert "CONTENT STUDIO v2" in a["system"] and "HOOK-FORMEL" in a["system"]
    assert "UNGARISCHE TRADITION" in a["frage"] and "STERNSTAND ZUR VERÖFFENTLICHUNG" in a["frage"]
    assert "21.12. 05:00" in a["frage"]
    de = tagesplan._auftrag(himmel.aufbereiten(SKY, date(2026, 12, 21), "de"), "de", [])
    assert "CONTENT STUDIO v2" not in de["system"] and "UNGARISCHE TRADITION" not in de["frage"]


def test_mond_emoji_nur_bei_voll_und_neumond():
    """19.12. (Wunsch Attila): „Írj egy 🌕-t“ nur am Tag des exakten Voll-/Neumonds erlaubt."""
    import stil_pruefung
    info = {"datum": "2026-12-24", "ereignisse": {"phasen": [{"phase": "full_moon", "exakt": "2026-12-24T02:28:00+01:00"}]}}
    assert himmel.mondtag(info) == "full_moon"
    assert himmel.mondtag({**info, "datum": "2026-12-23"}) is None
    post = {"art": "reel", "text": "Valami szép.\n\nHa érzed a telihold erejét, írj egy 🌕-t", "skript": {}}
    koeder = lambda b: [x for x in b if "Köder" in x]
    assert koeder(stil_pruefung.befunde(post, "hu"))                       # normaler Tag: Köder
    assert not koeder(stil_pruefung.befunde(post, "hu", mondtag=True))     # Vollmond: erlaubt
    herz = {**post, "text": "Írj egy ❤️-t"}
    assert koeder(stil_pruefung.befunde(herz, "hu", mondtag=True))         # andere Emojis bleiben verboten
    assert "🌕" in tagesplan.mond_emoji_text("full_moon", "hu") and "🌑" in tagesplan.mond_emoji_text("new_moon", "hu")


def test_hook_wie_text_und_sternsagen():
    """21.12.: erste Zeile im Video = spannender erster Satz des Post-Texts; Sternsagen jeden 2. Tag; keine Menschen-Videos."""
    import hagyomany, stock
    p = {"art": "reel", "text": "Bika, tudtad, hogy a te csillagképed hátán egy tyúk ül a csibéivel? Nagyanyáink még "
         "ismerték a nevét… 🌟 #soraya #bika", "skript": {"hook": "A Bika csillagkép hátán egy apró csillagcsokor ragyog:"}}
    tagesplan.hook_wie_text(p)
    assert p["skript"]["hook"] == "Bika, tudtad, hogy a te csillagképed hátán egy tyúk ül a csibéivel?"
    ohne = {"art": "reel", "text": "Ma szép napod lesz.", "skript": {"hook": "Rák, egyet kivéve."}}
    tagesplan.hook_wie_text(ohne)
    assert ohne["skript"]["hook"] == "Rák, egyet kivéve."                    # kein neugieriger Satz: bleibt
    fest = {"art": "reel", "_reel_nr": 2, "text": "Kos, tudtad, hogy…?", "skript": {"hook": tagesplan.FESTE_HOOKS["stopp"]["hu"]}}
    tagesplan.hook_wie_text(fest)
    assert fest["skript"]["hook"] == tagesplan.FESTE_HOOKS["stopp"]["hu"]    # fester Format-Hook bleibt
    sagen = [hagyomany.zuteilung(date(2026, 12, d))["reel"]["key"] for d in range(20, 28, 2)]
    assert all(k in {s[0] for s in hagyomany.STERNSAGEN} for k in sagen) and len(set(sagen)) > 1
    assert "fiastyuk" in hagyomany.finde("Ismered a Fiastyúkot?")["brauch"]
    assert hagyomany.sternsage_fuer(date(2026, 7, 2)) is None or hagyomany.sternsage_fuer(date(2026, 7, 2))[0] != "fiastyuk"
    assert stock.ist_mensch_treffer({"tags": "fog, forest, man, walking"}) and not stock.ist_mensch_treffer({"tags": "fog, forest, winter"})


def test_nur_ungarisch_abgewaehlt_bleibt_abgewaehlt(frische_db):
    """22.12.: Instagram auf Englisch schaltete EN im Tagesplan immer wieder ein."""
    db.setze_einstellung("nur_ungarisch_2212", None)
    assert tagesplan.nur_ungarisch_einmal() is True
    assert tagesplan.sprachen() == ["hu"]
    e = {"sprache": "en", "sprache_pl": {"facebook": "hu"}, "plattformen": {"facebook": True, "instagram": True}}
    assert posten.benoetigte_sprachen(e, [HEUTE]) == ["en", "hu"]
    assert posten.aktive_sprachen(e, [HEUTE]) == ["hu"]
    d = client.get("/posten", headers=AUTH).json()
    assert "en" not in d["benoetigt"] or d["benoetigt"] == ["en"]       # nur Warnung, wenn sonst gar nichts rausginge
    tagesplan.sprachen_setzen(["hu", "en"])               # spätere eigene Auswahl bleibt
    assert tagesplan.nur_ungarisch_einmal() is False
    assert set(tagesplan.sprachen()) == {"en", "hu"}
    seite = open("dashboard.html", encoding="utf-8").read()
    assert "sprachen: [...jetzt, ...fehlt]" not in seite


def test_aufgaben_abhaken_und_hashtag_regel(frische_db):
    """22.12. (Paket 3): Haken je Tag bleiben gemerkt, ändern aber keinen Post; überall gilt 3–5 Hashtags."""
    import format_pruefung as fp
    assert client.get("/aufgaben", headers=AUTH).json() == {"fertig": {}}
    haken = lambda **k: client.put("/aufgaben", headers=AUTH, json=k)     # noqa: E731
    haken(datum="2026-12-22", aufgabe="p1")
    r = haken(datum="2026-12-22", aufgabe="kommentare").json()["fertig"]
    assert r == {"2026-12-22": ["p1", "kommentare"]}
    assert haken(datum="2026-12-22", aufgabe="p1", fertig=False).json()["fertig"]["2026-12-22"] == ["kommentare"]
    assert client.get("/aufgaben", headers=AUTH).json()["fertig"]["2026-12-22"] == ["kommentare"]
    assert haken(datum="quatsch", aufgabe="p1").status_code == 422
    assert client.get("/aufgaben").status_code == 401
    drei = " | ".join(fp.befunde(_v2_reel(hashtags=["#soraya", "#rák", "#hold"]), "hu", None, False))
    assert "Hashtags –" not in drei


def test_abo_kalender_pruefung_und_bilder(monkeypatch, frische_db):
    """23.12. (Wunsch Attila „professionell“): Kalender mit Stand, Prüfung vor dem Zeigen, eigene Bilder, Merker."""
    import io
    import abo, abo_bild
    from PIL import Image
    k = abo.kalender(date(2026, 12, 25), [])
    assert [(x["datum"], x["format"]) for x in k[:4]] == [("2026-12-27", "woche"), ("2027-01-01", "monat"), ("2027-01-03", "woche"), ("2027-01-07", "ritual")]
    assert ("2027-01-13", "traum") in [(x["datum"], x["format"]) for x in k] and ("2027-01-27", "frage") in [(x["datum"], x["format"]) for x in k]
    assert abo.kalender(date(2026, 12, 28), [])[0]["stand"] == "faellig"        # Woche geht noch bis Dienstag
    text, winkel = abo.zeitraum_himmel(date(2026, 12, 28), date(2027, 1, 3))
    assert "Nap–Mars Trigon" in text and {"a": "Sun", "b": "Mars", "aspect": "trine"} in winkel
    # erster Entwurf ohne Halak -> wird einmal gezielt verbessert, danach vollständig
    namen = abo_bild.ZEICHEN
    def entwurf(n):
        return {"titel": "Heti horoszkóp", "untertitel": "December 28. – január 3.", "hashtags": ["#heti"], "kurz": ["Egy régi terv új lendületet kap."] * n,
                "text": "\n\n".join(f"{z} – Egy régi terv új lendületet kap, és a hét közepén jó beszélgetés vár rád az asztalnál. "
                                    "Csütörtökön könnyebben haladsz, mint gondolnád." for z in namen[:n]) + "\n\nKöszönöm! Te mire vársz?"}
    fragen = []
    monkeypatch.setattr(abo, "frage_json", lambda s, f, sc, **k: fragen.append(f) or entwurf(11 if len(fragen) == 1 else 12))
    monkeypatch.setattr(abo.lektorat, "frage_json", lambda *a, **k: {"korrekturen": []})
    p = abo.schreiben("woche", date(2026, 12, 27))
    assert len(fragen) == 2 and "Halak" in fragen[1].split("Korrigiere")[1] and "Nap–Mars" in fragen[0]
    assert p["meta"]["pruefung"] == [] and len(p["meta"]["abo_zeichen"]) == 12
    for nr in range(1, 6):
        r = client.get(f"/medien/{p['id']}/folie/{nr}", headers=AUTH)
        assert r.status_code == 200 and Image.open(io.BytesIO(r.content)).size == (1080, 1350)
    assert client.get(f"/medien/{p['id']}/folie/6", headers=AUTH).status_code == 404
    assert client.get("/abo/ankuendigung.jpg?format=story", headers=AUTH).status_code == 200
    # Merker „gepostet“ ändert nur den Abo-Merker, nicht den Status
    monkeypatch.setattr(himmel, "heute", lambda: date(2026, 12, 27))
    assert client.get("/abo", headers=AUTH).json()["faellig"][0]["stand"] == "fertig"
    d = client.post(f"/abo/{p['id']}/gepostet", json={"an": True}, headers=AUTH).json()
    assert d["faellig"][0]["stand"] == "gepostet" and d["monat"]["gepostet"] == 1
    assert db.lade_post(p["id"])["status"] == "entwurf"
    assert client.post("/abo/99999/gepostet", json={"an": True}, headers=AUTH).status_code == 404
    assert client.put("/abo/start/aktiv", json={"an": True}, headers=AUTH).json()["start"] == {"aktiv": True, "ankuendigung": False}
    assert client.put("/abo/start/quatsch", json={}, headers=AUTH).status_code == 400
    assert client.post("/abo", json={"format": "woche", "datum": "2028-01-01"}, headers=AUTH).status_code == 400


def test_reel_text_nie_abgeschnitten():
    """25.12.: „Nyilas, a szavak bolygója, a Merkúr ma még nálad jár: …“ stand als Kopfzeile ohne Umbruch und war abgeschnitten."""
    import reel
    satz = "Nyilas, a szavak bolygója, a Merkúr ma még nálad jár: mondj ki bátran valami szépet"
    assert reel.zeichen_kopf(satz) == ("", satz)
    assert reel.zeichen_kopf("Rák: ma pihenj") == ("Rák", "Ma pihenj")
    assert reel.zeichen_kopf("Rák, Skorpió és Halak: ma pihenj")[0] == "Rák, Skorpió és Halak"
    assert reel.zeichen_kopf("3. Vízöntő – új ötlet")[0] == "3. Vízöntő"
    assert reel.zeichen_kopf("A Nap-Mars trigon Nyilasban segít")[0] == ""
    for text in (satz, "Oroszlán, Vízöntő, Skorpió: ma este valaki rád gondol", "Nyilas: " + "egy hosszú mondat a hosszú estéről " * 3,
                 "Nyilas, karácsony után régen különös vendégek kopogtattak a házaknál – vajon miért várta őket mindenki?"):
        for gross in (False, True):
            karte, kaesten = reel._textkarte(text, breite=940, groesse=90, name="cormorant", farbe="#F6E3B4", gold=True, name_gross=gross)
            alpha = karte.getchannel("A").point(lambda v: 255 if v > 245 else 0)       # nur die Schrift, nicht der weiche Schein
            x0, _, x1, y1 = alpha.getbbox()
            assert x0 >= 4 and x1 <= karte.width - 4 and y1 < karte.height, (text, gross, x0, x1)


def test_themen_januar_und_genug_ideen():
    """27.12. (Wunsch Attila): Themen fuer Neujahr/Jaenner, genug Ideen je Format, Himmelsanlaesse nur in ihrem Jahr."""
    import themen, medien, stil_pruefung, astro_pruefung
    alle = themen._laden()
    assert len({t["key"] for t in alle}) == len(alle)
    zahl = {f: sum(t["format"] == f for t in alle) for f in ("raetsel", "wissen", "titok", "kapcsolat")}
    assert zahl["raetsel"] == 12 and min(zahl.values()) >= 12
    for t in alle:
        if t["key"].startswith(("egyet_", "titok_")):
            assert t["hook_idee"].startswith(t["zeichen"] + ",") and len(t["hook_idee"].split()) <= 14, t["key"]
        assert not stil_pruefung.befunde({"art": "post", "text": t["hook_idee"]}, "hu"), t["key"]
    assert themen.anlass(date(2027, 1, 7))["key"] == "ujhold_bak" and themen.anlass(date(2028, 1, 7)) is None
    assert themen.anlass(date(2028, 1, 1))["key"] == "ujev_elso_nap"
    benutzt, folge = set(), []
    for w in range(9):                                                   # neun Dienstage ohne Wiederholung
        i = themen.idee(date(2027, 3, 2) + timedelta(7 * w), None, benutzt, "raetsel")
        folge.append(i["key"]); benutzt.add(i["key"])
    assert len(set(folge)) == 9
    voll = {t["key"] for t in alle}
    assert themen.idee(date(2027, 3, 2), None, voll, "raetsel")["format"] == "raetsel"
    for t in alle:                                                       # Sonntag ist App-Reel, Montag die Woche
        if t.get("jahr") == 2027:
            assert date(2027, *map(int, t["datum"].split("-"))).weekday() not in (0, 6), t["key"]


def test_element_3d_bilder():
    import medien
    for e in range(4):
        b = medien.element_3d(e, 60)
        assert b is not None and b.size == (60, 60) and b.mode == "RGBA"
    assert medien.element_3d(5, 40).size == (40, 40)          # Index wird auf 0–3 gefaltet


def test_storys_wechseln_taeglich():
    """Attila 30.12.: Storys sollen nicht jeden Tag gleich aussehen (Bild und Knopf wechseln)."""
    from datetime import date, timedelta
    bilder, knoepfe = set(), set()
    for i in range(6):
        post = {"id": 7, "art": "story", "sprache": "hu", "titel": "Közös szokások", "text": "Mi a ti rituálétok?",
                "geplant_fuer": date(2027, 1, 1) + timedelta(days=i),
                "meta": {"thema": "Liebe & Beziehung", "phase_index": 4, "beleuchtung": 0.9}}
        st = _medien.stil(post)
        bilder.add((st["aufbau"], st.get("symbol")))
        knoepfe.add(_medien.STORY_KNOPF["hu"][_medien.story_tag(post) % 4])
    assert len(bilder) >= 4 and ("mond", None) in bilder
    assert len(knoepfe) == 4
    # nennt die Story ein Sternzeichen, kommt das 3D-Medaillon bzw. das 3D-Element
    arten = set()
    for i in range(3):
        st = _medien.stil({"art": "story", "sprache": "hu", "titel": "Oroszlán: a szív bátorsága",
                           "geplant_fuer": date(2027, 1, 1) + timedelta(days=i), "meta": {"thema": "Sternzeichen im Fokus"}})
        assert st["aufbau"] == "bild3d" and st["bild3d"][1] == 4
        arten.add(st["bild3d"][0])
    assert arten == {"zeichen3d", "element3d"}
    # jedes Story-Symbol gibt es als goldene 3D-Muenze aus Blender
    import symbole
    for name in symbole.MOTIVE:
        assert _medien.symbol_3d(name, 64) is not None, name
    for f in ("story",):
        img = _medien.bild({"id": 9, "art": "story", "sprache": "hu", "titel": "Oroszlán: a szív bátorsága", "text": "Te is?",
                            "geplant_fuer": date(2027, 1, 2), "meta": {"thema": "Sternzeichen im Fokus"}}, f)
        assert img.size == (1080, 1920)


def test_muenzen_im_content_studio():
    """Ueberschriften im Content Studio zeigen goldene 3D-Muenzen; jede verwendete Datei ist vorhanden."""
    import re as _re
    from pathlib import Path
    html = Path(main.__file__).with_name("dashboard.html").read_text(encoding="utf-8")
    namen = set(_re.findall(r'/muenzen/([a-z]+)\.webp', html))
    assert len(namen) >= 15
    for n in namen:
        r = client.get(f"/muenzen/{n}.webp", headers=AUTH)
        assert r.status_code == 200 and r.headers["content-type"] == "image/webp", n
    assert client.get("/muenzen/krone.webp").status_code == 401
    assert client.get("/muenzen/gibtsnicht.webp", headers=AUTH).status_code == 404
    assert client.get("/muenzen/Krone1.webp", headers=AUTH).status_code == 404
