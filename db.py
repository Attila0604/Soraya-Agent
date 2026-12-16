"""
Datenbank-Anbindung an die PostgreSQL-Datenbank von Railway.
Railway stellt die Verbindung ueber die Variable DATABASE_URL bereit.
"""

import json
import os
from datetime import date

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

DATABASE_URL = os.environ.get("DATABASE_URL", "")

STATUS = ("entwurf", "freigegeben", "gepostet", "gestoppt")   # gestoppt = "Nicht posten"


def _verbindung():
    if not DATABASE_URL:
        raise RuntimeError(
            "DATABASE_URL fehlt. Bitte in Railway eine PostgreSQL-Datenbank "
            "hinzufuegen und mit dem Service verbinden."
        )
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)


def init_db():
    """Legt Tabellen und neue Spalten an, falls sie noch nicht existieren."""
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            """
            create table if not exists soraya_posts (
                id          bigint generated always as identity primary key,
                platform    text not null,
                text        text not null,
                hashtags    text,
                status      text not null default 'entwurf',
                created_at  timestamptz not null default now()
            );
            """
        )
        # Redaktionsplan, Sprachen, Bilder, Tagesplan (seit Version 0.6)
        for spalte in (
            "sprache text not null default 'de'",
            "art text not null default 'post'",
            "titel text",
            "untertitel text",
            "skript jsonb",
            "meta jsonb",
            "quelle text not null default 'studio'",
            "geplant_fuer date",
            "gepostet_am timestamptz",
            "aktualisiert timestamptz not null default now()",
        ):
            cur.execute(f"alter table soraya_posts add column if not exists {spalte};")
        cur.execute("create index if not exists soraya_posts_plan on soraya_posts (geplant_fuer, sprache);")
        cur.execute(
            """
            create table if not exists soraya_zielgruppen (
                id          bigint generated always as identity primary key,
                bereich     text not null,
                profil      jsonb not null,
                created_at  timestamptz not null default now()
            );
            """
        )
        # Schalter aus dem Dashboard (z. B. Tagesplan-Automatik), seit Version 0.10
        cur.execute(
            """
            create table if not exists soraya_einstellungen (
                schluessel    text primary key,
                wert          jsonb not null,
                aktualisiert  timestamptz not null default now()
            );
            """
        )
        # Fertige Bilder und Reel-Videos (Zwischenspeicher, seit Version 0.11)
        cur.execute(
            """
            create table if not exists soraya_medien (
                post_id        bigint not null references soraya_posts(id) on delete cascade,
                art            text not null,
                fingerabdruck  text not null,
                mime           text not null,
                daten          bytea not null,
                erstellt       timestamptz not null default now(),
                primary key (post_id, art)
            );
            """
        )
        # Automatisch posten: ein Termin pro Post und Plattform (seit Version 0.12)
        cur.execute(
            """
            create table if not exists soraya_veroeffentlichungen (
                id            bigint generated always as identity primary key,
                post_id       bigint not null references soraya_posts(id) on delete cascade,
                plattform     text not null,
                geplant_um    timestamptz not null,
                status        text not null default 'geplant',
                versuche      int not null default 0,
                fehler        text,
                extern_id     text,
                url           text,
                aktualisiert  timestamptz not null default now(),
                unique (post_id, plattform)
            );
            """
        )
        cur.execute("create index if not exists soraya_veroeff_faellig on soraya_veroeffentlichungen (status, geplant_um);")
        # Zusaetzliche Pins (Pinterest): Karussell-Folien und der taegliche Sternzeichen-Pin, je an einem Feed-Post
        # haengend (seine Zahlen zaehlen zu dessen Pinterest-Zahlen) -- seit 07.11.2026
        cur.execute(
            """
            create table if not exists soraya_pins (
                id            bigint generated always as identity primary key,
                post_id       bigint not null references soraya_posts(id) on delete cascade,
                art           text not null,
                geplant_um    timestamptz not null,
                status        text not null default 'geplant',
                versuche      int not null default 0,
                fehler        text,
                extern_id     text,
                daten         jsonb,
                reichweite    int,
                gespeichert   int,
                aufrufe       int,
                aktualisiert  timestamptz not null default now(),
                unique (post_id, art)
            );
            """
        )
        # Kommentare auf Facebook: Stand je Kommentar (offen/erledigt) und die Antwort-Vorschlaege (seit 18.11.2026)
        cur.execute(
            """
            create table if not exists soraya_kommentare (
                id            text primary key,
                post_id       bigint,
                status        text not null default 'offen',
                vorschlag     jsonb,
                aktualisiert  timestamptz not null default now()
            );
            """
        )
        # Zielgruppe im Tagesplan verwenden, Land der Recherche (seit Version 0.9)
        cur.execute("alter table soraya_zielgruppen add column if not exists im_tagesplan boolean not null default false;")
        cur.execute("alter table soraya_zielgruppen add column if not exists land text;")
        # gespeichert (Instagram "Speichern") und aufrufe (Instagram/TikTok "Aufrufe") seit Version 0.13
        for spalte in ("reaktionen int", "kommentare int", "geteilt int", "zahlen_am timestamptz", "reichweite int",
                       "gespeichert int", "aufrufe int", "extern_stand text", "extern_geprueft timestamptz"):
            cur.execute(f"alter table soraya_veroeffentlichungen add column if not exists {spalte};")
        cur.execute(
            """
            create table if not exists soraya_tagesplaene (
                datum         date not null,
                sprache       text not null,
                status        text not null,
                versuche      int not null default 1,
                fehler        text,
                himmel        jsonb,
                erstellt      timestamptz not null default now(),
                aktualisiert  timestamptz not null default now(),
                primary key (datum, sprache)
            );
            """
        )
        conn.commit()


def _hashtags(werte) -> str:
    if isinstance(werte, str):
        return werte.strip()
    return " ".join(h.strip() for h in (werte or []) if h and h.strip())


def speichere_posts(posts: list[dict], *, quelle: str = "studio",
                    geplant_fuer: date | None = None, meta: dict | None = None) -> list[dict]:
    if not posts:
        return []
    gespeichert = []
    with _verbindung() as conn, conn.cursor() as cur:
        for p in posts:
            cur.execute(
                "insert into soraya_posts (platform, text, hashtags, sprache, art, titel, untertitel, "
                "skript, meta, quelle, geplant_fuer) "
                "values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) returning *;",
                (
                    p.get("platform", "instagram"),
                    p.get("text", ""),
                    _hashtags(p.get("hashtags")),
                    p.get("sprache", "de"),
                    p.get("art", "post"),
                    p.get("titel") or None,
                    p.get("untertitel") or None,
                    Jsonb(p["skript"]) if p.get("skript") else None,
                    Jsonb(meta) if meta else None,
                    quelle,
                    geplant_fuer,
                ),
            )
            gespeichert.append(cur.fetchone())
        conn.commit()
    return gespeichert


def lade_post(post_id: int) -> dict | None:
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute("select * from soraya_posts where id = %s;", (post_id,))
        return cur.fetchone()


def lade_posts_zeitraum(von: date, bis: date, *, sprachen: list[str] | None = None,
                        status: list[str] | None = None) -> list[dict]:
    """Nur Posts mit Datum im Zeitraum (fuer das Wochenpaket), nach Datum, Sprache, Art."""
    bedingungen, werte = ["geplant_fuer between %s and %s"], [von, bis]
    if sprachen:
        bedingungen.append("sprache = any(%s)")
        werte.append(list(sprachen))
    if status:
        bedingungen.append("status = any(%s)")
        werte.append(list(status))
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            f"select * from soraya_posts where {' and '.join(bedingungen)} "
            "order by geplant_fuer, sprache, case art when 'post' then 1 when 'reel' then 2 else 3 end, id;",
            werte,
        )
        return cur.fetchall()


def platz_belegt(post_id: int, plattform: str) -> bool:
    """Hat diese Plattform fuer denselben Tag, dieselbe Sprache und denselben Platz (Story, Feed-Post, Reel, 2. Reel)
    schon einen anderen Post (gepostet, laeuft oder geplant)? Dann kein zweiter -- z. B. nach "Neu erstellen"."""
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            "select 1 from soraya_posts neu join soraya_posts alt on alt.geplant_fuer = neu.geplant_fuer "
            " and alt.sprache = neu.sprache and alt.art = neu.art and alt.id <> neu.id "
            " and coalesce(alt.meta->>'reel_nr', '1') = coalesce(neu.meta->>'reel_nr', '1') "
            "join soraya_veroeffentlichungen v on v.post_id = alt.id and v.plattform = %s "
            " and v.status in ('fertig', 'laeuft', 'geplant') "
            "where neu.id = %s limit 1;", (plattform, post_id))
        return cur.fetchone() is not None


def plane_veroeffentlichung(post_id: int, plattform: str, geplant_um, *, zurueckgeben: bool = False):
    """Termin anlegen. Normal: bestehende bleiben unveraendert (Rueckgabe 1 = neu, 0 = gab es schon).
    zurueckgeben=True ("Jetzt posten"): Termin auf jetzt setzen und die id liefern."""
    with _verbindung() as conn, conn.cursor() as cur:
        if not zurueckgeben:
            cur.execute("insert into soraya_veroeffentlichungen (post_id, plattform, geplant_um) values (%s, %s, %s) "
                        "on conflict (post_id, plattform) do nothing returning id;", (post_id, plattform, geplant_um))
            neu = cur.fetchone() is not None
            conn.commit()
            return 1 if neu else 0
        cur.execute("select id, status from soraya_veroeffentlichungen where post_id = %s and plattform = %s;",
                    (post_id, plattform))
        da = cur.fetchone()
        if da and da["status"] in ("fertig", "laeuft"):
            raise ValueError("Dieser Post ist dort schon gepostet." if da["status"] == "fertig"
                             else "Wird gerade gepostet.")
        cur.execute("insert into soraya_veroeffentlichungen (post_id, plattform, geplant_um) values (%s, %s, %s) "
                    "on conflict (post_id, plattform) do update set geplant_um = excluded.geplant_um, "
                    "status = 'geplant', versuche = 0, fehler = null, aktualisiert = now() returning id;",
                    (post_id, plattform, geplant_um))
        zid = cur.fetchone()["id"]
        conn.commit()
        return zid


def lade_geplante_termine(ab) -> list[dict]:
    """Noch nicht gepostete Termine ab einem Zeitpunkt (zum Verschieben auf neue Uhrzeiten)."""
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute("select v.id, v.geplant_um, v.plattform, p.art, p.meta, p.sprache, p.geplant_fuer from soraya_veroeffentlichungen v "
                    "join soraya_posts p on p.id = v.post_id where v.status = 'geplant' and v.geplant_um >= %s;", (ab,))
        return cur.fetchall()


def verschiebe_termin(termin_id: int, geplant_um) -> None:
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute("update soraya_veroeffentlichungen set geplant_um = %s where id = %s and status = 'geplant';",
                    (geplant_um, termin_id))
        conn.commit()


def faellige_veroeffentlichungen(jetzt, max_versuche: int = 3) -> list[dict]:
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            "select * from soraya_veroeffentlichungen where geplant_um <= %s and ("
            " status = 'geplant'"
            " or (status = 'fehler' and versuche < %s and aktualisiert < now() - interval '15 minutes')"
            " or (status = 'laeuft' and aktualisiert < now() - interval '30 minutes' and versuche < %s)"
            ") order by geplant_um, id limit 20;",
            (jetzt, max_versuche, max_versuche),
        )
        return cur.fetchall()


def beanspruche_veroeffentlichung(zeile: dict) -> bool:
    """Termin fuer genau einen Durchlauf sperren (auf 'laeuft' setzen) -- nur wenn er seit dem Lesen unveraendert ist.
    So posten zwei Prozesse (z. B. alter und neuer Server waehrend eines Deploys) nie denselben Termin."""
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            "update soraya_veroeffentlichungen set status = 'laeuft', fehler = null, extern_stand = null, "
            "extern_geprueft = null, versuche = versuche + 1, aktualisiert = now() "
            "where id = %s and status = %s and aktualisiert is not distinct from %s returning id;",
            (zeile["id"], zeile["status"], zeile.get("aktualisiert")),
        )
        ok = cur.fetchone() is not None
        conn.commit()
    return ok


def setze_veroeffentlichung(zid: int, status: str, *, fehler: str | None = None, extern_id: str | None = None,
                            url: str | None = None, versuch: bool = False, extern_stand: str | None = None) -> None:
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            "update soraya_veroeffentlichungen set status = %s, fehler = %s, "
            "extern_id = coalesce(%s, extern_id), url = coalesce(%s, url), "
            "extern_stand = %s, extern_geprueft = case when %s::text is null then null else now() end, "
            "versuche = versuche + %s, aktualisiert = now() where id = %s;",
            (status, fehler, extern_id, url, extern_stand, extern_stand, 1 if versuch else 0, zid),
        )
        conn.commit()


def tiktok_nachzupruefen(stunden: int = 48, alle_min: int = 5) -> list[dict]:
    """TikTok-Uploads, deren Verarbeitung noch nicht als fertig gemeldet ist (aeltere Termine ohne Stand:
    publish_id beginnt mit "v_")."""
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            "select id, post_id, extern_id, extern_stand, aktualisiert from soraya_veroeffentlichungen "
            "where plattform = 'tiktok' and status = 'fertig' and (extern_stand is not null or extern_id like 'v\\_%%') "
            "and coalesce(extern_stand, '') not in ('SEND_TO_USER_INBOX', 'PUBLISH_COMPLETE') "
            "and aktualisiert > now() - make_interval(hours => %s) "
            "and (extern_geprueft is null or extern_geprueft < now() - make_interval(mins => %s)) "
            "order by id limit 10;", (stunden, alle_min))
        return cur.fetchall()


def tiktok_abgelehnt(zid: int, fehler: str, max_versuche: int = 3) -> None:
    """Fehler ohne automatischen neuen Versuch (Attila entscheidet mit „Jetzt: TikTok“)."""
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute("update soraya_veroeffentlichungen set status = 'fehler', fehler = %s, extern_stand = 'FAILED', "
                    "extern_geprueft = now(), versuche = greatest(versuche, %s), aktualisiert = now() where id = %s;",
                    (fehler, max_versuche, zid))
        conn.commit()


def setze_extern_stand(zid: int, stand: str) -> None:
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute("update soraya_veroeffentlichungen set extern_stand = %s, extern_geprueft = now() where id = %s;",
                    (stand, zid))
        conn.commit()


def alle_veroeffentlicht(post_id: int) -> bool:
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute("select count(*) as n, count(*) filter (where status = 'fertig') as f "
                    "from soraya_veroeffentlichungen where post_id = %s;", (post_id,))
        z = cur.fetchone()
    return z["n"] > 0 and z["n"] == z["f"]


def lade_veroeffentlichungen(von, bis, limit: int = 200) -> list[dict]:
    """Termine im Zeitraum (fuers Dashboard), mit den wichtigsten Post-Feldern."""
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            "select v.*, p.titel, p.art, p.sprache, p.status as post_status, p.geplant_fuer, "
            "(p.meta->>'reel_nr')::int as reel_nr "
            "from soraya_veroeffentlichungen v join soraya_posts p on p.id = v.post_id "
            "where v.geplant_um between %s and %s order by v.geplant_um, v.plattform limit %s;",
            (von, bis, limit),
        )
        return cur.fetchall()


def lade_gepostete(plattform: str, seit, limit: int = 30) -> list[dict]:
    """Erfolgreich gepostete Beitraege einer Plattform (neueste zuerst), fuer die Reaktionen."""
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            "select v.post_id, v.extern_id, v.url, v.aktualisiert, p.titel, p.art, p.sprache "
            "from soraya_veroeffentlichungen v join soraya_posts p on p.id = v.post_id "
            "where v.plattform = %s and v.status = 'fertig' and v.extern_id is not null and v.aktualisiert >= %s "
            "order by v.aktualisiert desc limit %s;",
            (plattform, seit, limit),
        )
        return cur.fetchall()


def speichere_zahlen(post_id: int, plattform: str, reaktionen: int, kommentare: int, geteilt: int,
                     reichweite: int | None = None, gespeichert: int | None = None,
                     aufrufe: int | None = None) -> None:
    """Reaktionen eines geposteten Beitrags merken (fuer das Lernen ohne staendige API-Aufrufe).
    reichweite/gespeichert/aufrufe None = nicht gemessen (der alte Wert bleibt stehen)."""
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute("update soraya_veroeffentlichungen set reaktionen = %s, kommentare = %s, geteilt = %s, "
                    "reichweite = coalesce(%s, reichweite), gespeichert = coalesce(%s, gespeichert), "
                    "aufrufe = coalesce(%s, aufrufe), zahlen_am = now() where post_id = %s and plattform = %s;",
                    (reaktionen, kommentare, geteilt, reichweite, gespeichert, aufrufe, post_id, plattform))
        conn.commit()


def merke_extern_gepostet(post_id: int, plattform: str, extern_id: str, url: str | None, gepostet=None) -> None:
    """Ein Video, das ausserhalb von Soraya veroeffentlicht wurde (TikTok-Entwurf in der App gepostet oder selbst
    hochgeladen), als 'fertig' merken -- sonst haetten seine Zahlen keinen Platz. Ein schon fertiger Eintrag
    behaelt seine Zeit; die Video-ID ersetzt die Upload-ID (dann passt beim naechsten Abruf die ID direkt)."""
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            "insert into soraya_veroeffentlichungen (post_id, plattform, geplant_um, status, extern_id, url, aktualisiert) "
            "values (%s, %s, coalesce(%s, now()), 'fertig', %s, %s, coalesce(%s, now())) "
            "on conflict (post_id, plattform) do update set status = 'fertig', fehler = null, extern_id = excluded.extern_id, "
            "url = coalesce(excluded.url, soraya_veroeffentlichungen.url), "
            "aktualisiert = case when soraya_veroeffentlichungen.status = 'fertig' then soraya_veroeffentlichungen.aktualisiert "
            "else excluded.aktualisiert end;",
            (post_id, plattform, gepostet, str(extern_id), url, gepostet),
        )
        conn.commit()


def lade_gemerkte_zahlen(plattform: str, seit, limit: int = 30) -> list[dict]:
    """Gepostete Beitraege einer Plattform mit den zuletzt gemerkten Zahlen (ohne API-Aufruf)."""
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            "select v.post_id, v.extern_id, v.url, v.aktualisiert as gepostet, v.reaktionen, v.kommentare, v.geteilt, "
            "v.reichweite, v.gespeichert, v.aufrufe, v.zahlen_am, p.titel, p.art, p.sprache "
            "from soraya_veroeffentlichungen v join soraya_posts p on p.id = v.post_id "
            "where v.plattform = %s and v.status = 'fertig' and v.aktualisiert >= %s "
            "order by v.aktualisiert desc limit %s;",
            (plattform, seit, limit),
        )
        return cur.fetchall()


def lade_cockpit_zeilen(seit, limit: int = 2000) -> list[dict]:
    """Je geposteter Beitrag und Plattform die gemerkten Zahlen (fuers Zahlen-Cockpit, ohne API-Aufruf)."""
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            "select v.post_id, v.plattform, v.aktualisiert as gepostet, v.geplant_um, v.url, v.reaktionen, v.kommentare, v.geteilt, "
            "v.reichweite, v.gespeichert, v.aufrufe, v.zahlen_am, p.titel, p.art, p.sprache, p.meta, "
            "coalesce(p.aktualisiert, p.created_at) as post_stand "
            "from soraya_veroeffentlichungen v join soraya_posts p on p.id = v.post_id "
            "where v.status = 'fertig' and v.aktualisiert >= %s order by v.aktualisiert limit %s;",
            (seit, limit),
        )
        return cur.fetchall()


def lade_lern_posts(seit) -> list[dict]:
    """Gepostete Beitraege mit gemerkten Reaktionen (summiert ueber die Plattformen)."""
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            "select p.id, p.titel, p.art, p.sprache, p.meta, min(v.aktualisiert) as gepostet, "
            "coalesce(sum(v.reaktionen), 0) as reaktionen, coalesce(sum(v.kommentare), 0) as kommentare, "
            "coalesce(sum(v.geteilt), 0) as geteilt, coalesce(sum(v.reichweite), 0) as reichweite, "
            "coalesce(sum(v.gespeichert), 0) as gespeichert, "
            # gemessen: Zahlen geholt -- bei Storys nur, wenn es Reichweite/Aufrufe gab (eine abgelaufene Story
            # ohne Insights ist nicht "0 Punkte", sondern nie gemessen)
            "bool_or(v.zahlen_am is not null and (p.art <> 'story' or v.reichweite is not null "
            "or v.aufrufe is not null)) as gemessen "
            "from soraya_veroeffentlichungen v join soraya_posts p on p.id = v.post_id "
            "where v.status = 'fertig' and v.aktualisiert >= %s group by p.id order by gepostet desc limit 200;",
            (seit,),
        )
        return cur.fetchall()


def lade_medium(post_id: int, art: str, fingerabdruck: str) -> bytes | None:
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute("select daten from soraya_medien where post_id = %s and art = %s and fingerabdruck = %s;",
                    (post_id, art, fingerabdruck))
        zeile = cur.fetchone()
    return bytes(zeile["daten"]) if zeile else None


def lade_abo_posts(limit: int = 20) -> list[dict]:
    """Die letzten Beitraege nur fuer Abonnenten (abo.py), neueste zuerst."""
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute("select * from soraya_posts where quelle = 'abo' order by created_at desc, id desc limit %s;", (limit,))
        return cur.fetchall()


def loesche_medien(post_id: int, arten: tuple[str, ...]) -> None:
    """Zwischengespeicherte Medien eines Posts verwerfen (z. B. nach „Anderes Video“ -- der Hintergrund zaehlt nicht
    zum Fingerabdruck)."""
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute("delete from soraya_medien where post_id = %s and art = any(%s);", (post_id, list(arten)))
        conn.commit()


def benutzte_video_ids(tage: int = 21, ohne_post: int | None = None) -> set[str]:
    """IDs der echten Hintergrund-Videos der Reels der letzten Tage (damit kein Video doppelt kommt)."""
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            "select meta->'hintergrund'->'video'->>'id' as vid from soraya_posts where art = 'reel' "
            "and coalesce(geplant_fuer, created_at::date) >= current_date - %s and id <> %s "
            "and meta->'hintergrund'->'video'->>'id' is not null;", (tage, ohne_post or -1))
        return {str(z["vid"]) for z in cur.fetchall()}


def speichere_medium(post_id: int, art: str, fingerabdruck: str, mime: str, daten: bytes) -> None:
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            "insert into soraya_medien (post_id, art, fingerabdruck, mime, daten) values (%s, %s, %s, %s, %s) "
            "on conflict (post_id, art) do update set fingerabdruck = excluded.fingerabdruck, mime = excluded.mime, "
            "daten = excluded.daten, erstellt = now();",
            (post_id, art, fingerabdruck, mime, daten),
        )
        # alte Videos/Bilder nicht ewig aufheben
        cur.execute("delete from soraya_medien where erstellt < now() - interval '21 days';")
        conn.commit()


def lade_posts(limit: int = 50, *, von: date | None = None, bis: date | None = None,
               sprache: str | None = None, status: str | None = None,
               himmel: bool | None = None) -> list[dict]:
    """himmel=False: nur eigene Posts (Studio/Webseite), neueste zuerst."""
    bedingungen, werte = [], []
    if himmel is not None:
        bedingungen.append("quelle = 'himmel'" if himmel else "quelle <> 'himmel'")
    bedingungen.append("quelle <> 'abo'")          # Abo-Beitraege (abo.py) haben einen eigenen Bereich, nie im Plan
    if von and bis:
        # Posts im Zeitraum plus alle ohne Datum (die gehoeren noch eingeplant)
        bedingungen.append("(geplant_fuer between %s and %s or geplant_fuer is null)")
        werte += [von, bis]
    if sprache:
        bedingungen.append("sprache = %s")
        werte.append(sprache)
    if status:
        bedingungen.append("status = %s")
        werte.append(status)
    wo = ("where " + " and ".join(bedingungen)) if bedingungen else ""
    werte.append(max(1, min(int(limit), 500)))
    reihenfolge = ("created_at desc, id desc" if himmel is False
                   else "geplant_fuer desc nulls last, created_at desc")
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            f"select * from soraya_posts {wo} order by {reihenfolge} limit %s;",
            werte,
        )
        return cur.fetchall()


_AENDERBAR = {"text", "hashtags", "titel", "untertitel", "status", "geplant_fuer", "platform", "skript"}


def aendere_post(post_id: int, felder: dict) -> dict | None:
    felder = {k: v for k, v in felder.items() if k in _AENDERBAR}
    if "status" in felder and felder["status"] not in STATUS:
        raise ValueError("Unbekannter Status.")
    if "hashtags" in felder:
        felder["hashtags"] = _hashtags(felder["hashtags"])
    if "skript" in felder:          # Reel-Texte (Hook, Einblendungen, Schluss) -- als JSON speichern
        if not isinstance(felder["skript"], dict):
            raise ValueError("Skript muss ein Objekt sein.")
        felder["skript"] = Jsonb(felder["skript"])
    if not felder:
        raise ValueError("Nichts zu ändern.")
    setzen = [f"{k} = %s" for k in felder]
    werte = list(felder.values())
    if "status" in felder:
        setzen.append("gepostet_am = case when %s = 'gepostet' then coalesce(gepostet_am, now()) else null end")
        werte.append(felder["status"])
    setzen.append("aktualisiert = now()")
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(f"update soraya_posts set {', '.join(setzen)} where id = %s returning *;", werte + [post_id])
        zeile = cur.fetchone()
        conn.commit()
    return zeile


def setze_meta(post_id: int, schluessel: str, wert) -> None:
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute("update soraya_posts set meta = coalesce(meta, '{}'::jsonb) || jsonb_build_object(%s::text, %s::jsonb) "
                    "where id = %s;", (schluessel, Jsonb(wert), post_id))
        conn.commit()


def loesche_post(post_id: int) -> bool:
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute("delete from soraya_posts where id = %s;", (post_id,))
        geloescht = cur.rowcount > 0
        conn.commit()
    return geloescht


def speichere_zielgruppe(bereich: str, profil: dict, land: str | None = None) -> dict:
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            "insert into soraya_zielgruppen (bereich, profil, land) "
            "values (%s, %s, %s) returning *;",
            (bereich, json.dumps(profil), land),
        )
        zeile = cur.fetchone()
        conn.commit()
    return zeile


def lade_zielgruppen(limit: int = 20) -> list[dict]:
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            "select * from soraya_zielgruppen order by created_at desc, id desc limit %s;",
            (limit,),
        )
        return cur.fetchall()


def lade_einstellung(schluessel: str, standard=None):
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute("select wert from soraya_einstellungen where schluessel = %s;", (schluessel,))
        zeile = cur.fetchone()
    return zeile["wert"] if zeile else standard


def setze_einstellung(schluessel: str, wert) -> None:
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            "insert into soraya_einstellungen (schluessel, wert) values (%s, %s) "
            "on conflict (schluessel) do update set wert = excluded.wert, aktualisiert = now();",
            (schluessel, Jsonb(wert)),
        )
        conn.commit()


def setze_zielgruppe_im_tagesplan(zielgruppe_id: int, an: bool) -> dict | None:
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            "update soraya_zielgruppen set im_tagesplan = %s where id = %s returning *;",
            (bool(an), zielgruppe_id),
        )
        zeile = cur.fetchone()
        conn.commit()
    return zeile


# ---------------------------------------------------------------------------
# Tagesplan: pro Datum und Sprache genau ein Lauf (Sperre ueber die Datenbank,
# damit auch bei Neustarts nichts doppelt erzeugt wird)
# ---------------------------------------------------------------------------
def beanspruche_tagesplan(datum: date, sprache: str, *, erzwingen: bool = False, manuell: bool = False) -> bool:
    """True, wenn dieser Aufruf den Tagesplan jetzt erstellen darf.
    erzwingen: alles ausser laufenden Laeufen neu; manuell (Knopf): Fehler sofort wiederholen;
    sonst (Zeitplan): Fehler hoechstens 3x, mit 30 Minuten Abstand."""
    haengt = ("(soraya_tagesplaene.status = 'laeuft' "
              " and soraya_tagesplaene.aktualisiert < now() - interval '15 minutes')")
    if erzwingen:
        bedingung = "soraya_tagesplaene.status <> 'laeuft' or " + haengt
    elif manuell:
        bedingung = "soraya_tagesplaene.status = 'fehler' or " + haengt
    else:
        bedingung = (
            "(soraya_tagesplaene.status = 'fehler' and soraya_tagesplaene.versuche < 3 "
            " and soraya_tagesplaene.aktualisiert < now() - interval '30 minutes') or " + haengt
        )
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            "insert into soraya_tagesplaene (datum, sprache, status) values (%s, %s, 'laeuft') "
            "on conflict (datum, sprache) do update set status = 'laeuft', fehler = null, "
            "versuche = case when %s then 1 else soraya_tagesplaene.versuche + 1 end, aktualisiert = now() "
            f"where {bedingung} returning datum;",
            (datum, sprache, erzwingen),
        )
        erhalten = cur.fetchone() is not None
        conn.commit()
    return erhalten


def tagesplan_fertig(datum: date, sprache: str, himmel: dict) -> None:
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            "update soraya_tagesplaene set status = 'fertig', fehler = null, himmel = %s, aktualisiert = now() "
            "where datum = %s and sprache = %s;",
            (Jsonb(himmel), datum, sprache),
        )
        conn.commit()


def tagesplan_fehler(datum: date, sprache: str, fehler: str) -> None:
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            "update soraya_tagesplaene set status = 'fehler', fehler = %s, aktualisiert = now() "
            "where datum = %s and sprache = %s;",
            (fehler[:500], datum, sprache),
        )
        conn.commit()


def lade_tagesplaene(datum: date) -> list[dict]:
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            "select datum, sprache, status, versuche, fehler, himmel, erstellt, aktualisiert "
            "from soraya_tagesplaene where datum = %s order by sprache;",
            (datum,),
        )
        return cur.fetchall()


def lade_tagesplaene_zeitraum(von: date, bis: date) -> list[dict]:
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            "select datum, sprache, status, versuche, fehler, erstellt, aktualisiert "
            "from soraya_tagesplaene where datum between %s and %s order by datum, sprache;",
            (von, bis),
        )
        return cur.fetchall()


def loesche_tagesplan_entwuerfe(datum: date, sprache: str, auch_bearbeitete: bool = True) -> int:
    """Vor dem Neu-Erstellen: nur unbearbeitete Entwuerfe dieses Tages entfernen. Was schon auf einer Plattform
    ist (z. B. per Testpost-Knopf, Status bleibt dann "entwurf"), bleibt -- sonst verschwindet mit ihm der Eintrag
    "heute schon gepostet" und der neue Post ginge auf derselben Plattform ein zweites Mal raus."""
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            # "Alle neu erstellen" ersetzt auch bearbeitete Entwuerfe (sonst gab es zwei 2. Reels und das alte ging raus)
            "delete from soraya_posts p where quelle = 'himmel' and status in ('entwurf', 'freigegeben') "
            "and (%s or aktualisiert - created_at < interval '5 seconds') "
            "and geplant_fuer = %s and sprache = %s "
            "and not exists (select 1 from soraya_veroeffentlichungen v where v.post_id = p.id "
            "                and v.status in ('fertig', 'laeuft'));",
            (auch_bearbeitete, datum, sprache),
        )
        anzahl = cur.rowcount
        conn.commit()
    return anzahl


def letzte_anfaenge(sprache: str, tage: int = 7) -> list[str]:
    """Erste Zeilen der Feed-Posts und Reels der letzten Tage (gegen gleiche Anfaenge)."""
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            "select split_part(trim(text), E'\\n', 1) as anfang from soraya_posts where quelle = 'himmel' "
            "and sprache = %s and art in ('post', 'reel') and text is not null "
            "and geplant_fuer >= current_date - %s order by geplant_fuer desc limit 14;",
            (sprache, tage),
        )
        return [z["anfang"][:140] for z in cur.fetchall() if z["anfang"]]


def zaehle_format(sprache: str, thema: str, vor) -> int:
    """Wie viele Tage dieses Format in dieser Sprache schon hatte (fuer die Serien-Nummer)."""
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            "select count(distinct geplant_fuer) as n from soraya_posts where quelle = 'himmel' and sprache = %s "
            "and meta->>'thema' = %s and geplant_fuer < %s;",
            (sprache, thema, vor),
        )
        return int(cur.fetchone()["n"] or 0)


def letzte_texte(sprache: str, tage: int = 4) -> list[dict]:
    """Titel, Text und Reel-Skript der Tagesplan-Posts der letzten Tage (neueste zuerst) -- z. B. fuer die
    Sternzeichen, die zuletzt im Mittelpunkt standen."""
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            "select geplant_fuer, titel, text, skript, meta from soraya_posts where quelle = 'himmel' and sprache = %s "
            "and geplant_fuer >= current_date - %s and geplant_fuer < current_date + 2 order by geplant_fuer desc, id desc;",
            (sprache, tage),
        )
        return cur.fetchall()


def letzte_motive(sprache: str, tage: int = 2) -> list[str]:
    """Symbole der letzten Tage (neueste zuerst), damit die Bilder abwechseln."""
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            "select meta->>'motiv' as motiv from soraya_posts where quelle = 'himmel' and sprache = %s "
            "and meta->>'motiv' is not null and geplant_fuer >= current_date - %s and geplant_fuer < current_date + 1 "
            "order by geplant_fuer desc, id desc limit 16;",
            (sprache, tage),
        )
        return [z["motiv"] for z in cur.fetchall()]


def letzte_titel(sprache: str, tage: int = 7) -> list[str]:
    """Bild-Ueberschriften der letzten Tage, damit sich der Tagesplan nicht wiederholt."""
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            "select titel from soraya_posts where quelle = 'himmel' and sprache = %s and titel is not null "
            "and geplant_fuer >= current_date - %s order by geplant_fuer desc limit 45;",
            (sprache, tage),
        )
        return [z["titel"] for z in cur.fetchall()]


# ---------------------------------------------------------------------------
# Zusaetzliche Pins (pin_extras.py)
# ---------------------------------------------------------------------------
def plane_pin(post_id: int, art: str, geplant_um, daten: dict | None = None) -> int:
    """1 = neu angelegt, 0 = gab es schon (bleibt unveraendert)."""
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute("insert into soraya_pins (post_id, art, geplant_um, daten) values (%s, %s, %s, %s) "
                    "on conflict (post_id, art) do nothing returning id;", (post_id, art, geplant_um, Jsonb(daten or {})))
        neu = cur.fetchone() is not None
        conn.commit()
    return 1 if neu else 0


def faellige_pins(jetzt, max_versuche: int = 3) -> list[dict]:
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            "select * from soraya_pins where geplant_um <= %s and (status = 'geplant' "
            " or (status = 'fehler' and versuche < %s and aktualisiert < now() - interval '15 minutes') "
            " or (status = 'laeuft' and aktualisiert < now() - interval '30 minutes' and versuche < %s)) "
            "order by geplant_um, id limit 10;", (jetzt, max_versuche, max_versuche))
        return cur.fetchall()


def beanspruche_pin(zeile: dict) -> bool:
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute("update soraya_pins set status = 'laeuft', fehler = null, versuche = versuche + 1, aktualisiert = now() "
                    "where id = %s and status = %s and aktualisiert is not distinct from %s returning id;",
                    (zeile["id"], zeile["status"], zeile.get("aktualisiert")))
        ok = cur.fetchone() is not None
        conn.commit()
    return ok


def setze_pin(zid: int, status: str, *, fehler: str | None = None, extern_id: str | None = None) -> None:
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute("update soraya_pins set status = %s, fehler = %s, extern_id = coalesce(%s, extern_id), "
                    "aktualisiert = now() where id = %s;", (status, fehler, extern_id, zid))
        conn.commit()


def lade_pins(seit=None, status: str | None = None, limit: int = 200) -> list[dict]:
    bedingungen, werte = ["true"], []
    if seit is not None:
        bedingungen.append("geplant_um >= %s")
        werte.append(seit)
    if status:
        bedingungen.append("status = %s")
        werte.append(status)
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(f"select * from soraya_pins where {' and '.join(bedingungen)} order by geplant_um desc, id desc limit %s;",
                    (*werte, limit))
        return cur.fetchall()


def speichere_pin_zahlen(zid: int, reichweite: int, gespeichert: int, aufrufe: int) -> None:
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute("update soraya_pins set reichweite = %s, gespeichert = %s, aufrufe = %s where id = %s;",
                    (reichweite, gespeichert, aufrufe, zid))
        conn.commit()


def pinterest_feed_pins(tag) -> list[dict]:
    """Feed-Posts eines Tages, deren Pin auf Pinterest erschienen ist (mit Zeitpunkt), fuer die Zusatz-Pins."""
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            "select p.*, v.aktualisiert as gepinnt_um from soraya_posts p join soraya_veroeffentlichungen v "
            "on v.post_id = p.id and v.plattform = 'pinterest' and v.status = 'fertig' "
            "where p.geplant_fuer = %s and p.art = 'post' order by p.id;", (tag,))
        return cur.fetchall()


def lade_kommentar_staende(ids: list[str]) -> dict:
    if not ids:
        return {}
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute("select id, status, vorschlag from soraya_kommentare where id = any(%s);", (list(ids),))
        return {z["id"]: z for z in cur.fetchall()}


def setze_kommentar(kid: str, post_id: int | None = None, status: str | None = None, vorschlag=None) -> None:
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            "insert into soraya_kommentare (id, post_id, status, vorschlag) values (%s, %s, coalesce(%s, 'offen'), %s) "
            "on conflict (id) do update set post_id = coalesce(excluded.post_id, soraya_kommentare.post_id), "
            "status = coalesce(%s, soraya_kommentare.status), "
            "vorschlag = coalesce(excluded.vorschlag, soraya_kommentare.vorschlag), aktualisiert = now();",
            (kid, post_id, status, Jsonb(vorschlag) if vorschlag is not None else None, status))
        conn.commit()


def letzte_dreier_hooks(sprache: str, vor: date, tage: int = 2) -> list[str]:
    """Hooks der zweiten Reels (Drei-Zeichen-Check) der letzten Tage vor `vor` -- gegen dieselben Zeichen hintereinander."""
    with _verbindung() as conn, conn.cursor() as cur:
        cur.execute(
            "select skript from soraya_posts where quelle = 'himmel' and sprache = %s and art = 'reel' "
            "and (meta->>'reel_nr') = '2' and geplant_fuer < %s and geplant_fuer >= %s::date - %s;",
            (sprache, vor, vor, tage))
        return [((z.get("skript") or {}).get("hook") or "") for z in cur.fetchall()]
