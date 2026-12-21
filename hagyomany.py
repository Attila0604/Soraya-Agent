"""
hagyomany.py -- ungarische Braeuche (népszokások) und Sprichwoerter (közmondások) fuer die Posts (Content Studio v2,
Auftrag Attila 18.12.2026).

Jeder ungarische Post verbindet den Himmel mit einem bekannten Brauch oder Sprichwort. Nur Sprichwoerter, die jeder
Ungar kennt (Liste unten) -- keine seltenen oder erfundenen. Pro Tag jedes nur einmal.

- zuteilung(tag): je Eintrag (post, reel, story, reel2) ein eigener Brauch/Sprichwort -- deterministisch je Datum
- text(tag): Block fuer den Auftrag
- finde(text): welche Sprichwoerter/Braeuche ein Text enthaelt
- befunde(post, sprache): fehlt / unbekanntes Sprichwort / verbotenes Sprichwort / #hagyomány fehlt
- tages_befunde(posts): gleiches Sprichwort oder gleicher Brauch zweimal am Tag
"""
from __future__ import annotations

import random
import re
import unicodedata
from datetime import date

FORMAT = "Format"

SPRICHWOERTER = [
    "Mindenütt jó, de legjobb otthon", "Ahány ház, annyi szokás", "Néma gyereknek anyja sem érti a szavát",
    "Beszélni ezüst, hallgatni arany", "Aki mer, az nyer", "Bátraké a szerencse", "Ki mint vet, úgy arat",
    "Sok kicsi sokra megy", "Lassan járj, tovább érsz", "Minden kezdet nehéz",
    "Ne halaszd holnapra, amit ma megtehetsz", "Új barátért ne hagyd el a régit", "Jó tett helyébe jót várj",
    "Nem mind arany, ami fénylik", "Sírva vigad a magyar", "Ki korán kel, aranyat lel",
]
VERBOTEN = ["A jó szó fél egészség"]

# Braeuche: (Schluessel, Zeitraum (Monat, Tag) von-bis, Beschreibung fuer den Auftrag, Erkennungswoerter)
BRAEUCHE = [
    ("luca", ((12, 1), (12, 24)),
     "Luca-nap (december 13.): régen – a naptárreform előtt – ez volt az év legrövidebb napja. Lucabúza: búzát ültetnek, "
     "ha karácsonyig szépen kicsírázik, bő termés jön. Luca-alma: a lány Lucától karácsonyig minden nap beleharapott egy "
     "almába, és az első férfi, akit karácsonykor az utcán látott, lett a jövendőbelije. A Luca-naptól karácsonyig tartó "
     "12 nap időjárása megmutatja a következő év 12 hónapját.",
     r"\bLuca|lucabúz|luca-alm"),
    ("advent", ((11, 27), (12, 24)),
     "Advent: négy gyertya a koszorún, hetente eggyel több ég. A harmadik, a rózsaszín gyertya az öröm gyertyája.",
     r"\badvent|adventi koszorú|rózsaszín gyerty|gyertyát? gyújt"),
    ("tamas", ((12, 20), (12, 22)),
     "Szent Tamás napja (december 21.) – a téli napforduló napja, a leghosszabb éjszaka; utána a fény napról napra "
     "visszatér.",
     r"Szent Tamás|Tamás-nap|Tamás napj"),
    ("alma", ((12, 15), (12, 31)),
     "Palóc almaszokás: karácsonykor a családfő egy almát annyi szeletre vágott, ahányan a családban voltak. Aki evett "
     "belőle, úgy hitték, ha eltéved, az almára gondol, és hazatalál.",
     r"almát? (?:annyi|szeletre|cikkre)|szelet\w* alm|alma\w*,? amely hazavezet|hazavezet\w* .{0,20}alm|palóc"),
    ("fono", ((11, 1), (2, 28)),
     "Fonó: a téli estéken az asszonyok és lányok összegyűltek fonni, közben meséltek, énekeltek, nevettek.",
     r"\bfonó|fonóban|fonni"),
    ("bekules", ((12, 10), (12, 24)),
     "Karácsony előtti kibékülés: ünnep előtt kibékültek a haragosok, hogy tiszta szívvel üljenek az asztalhoz. És a "
     "mondás: „Hosszú, mint a téli nap karácsony felé” – vagyis nagyon rövid.",
     r"kibékül|haragos|téli nap karácsony felé"),
    ("szuletesnap", ((1, 1), (12, 31)),
     "Születésnap: Magyarországon nem köszöntünk fel előre (balszerencsét hozna) – csak a napján: „Isten éltessen!”",
     r"Isten éltessen|előre (?:nem )?(?:köszönt|gratulál)|felköszönt"),
]

# Ungarische Sternsagen (csillagmondák) -- echte Volksnamen des Himmels mit wahrem Himmelsbezug (Wunsch Attila 21.12.:
# „Bika, tudtad, hogy a te csillagképed hátán egy tyúk ül a csibéivel?“ – 88.000 Aufrufe, 209-mal geteilt in 17 Stunden).
# (Schluessel, Zeitraum, Beschreibung, Erkennungswoerter) wie BRAEUCHE; das erste Reel bekommt jeden 2. Tag eine davon.
STERNSAGEN = [
    ("fiastyuk", ((10, 1), (4, 15)),
     "Fiastyúk: a Bika csillagképben ragyogó apró csillagcsoport (Plejádok). Nagyanyáink kotlós tyúknak látták, "
     "amely a csibéit vezeti az égen. Téli estéken szabad szemmel is látszik – hat-hét kis csillag egy csokorban.",
     r"fiastyúk|kotlós|tyúk\w* .{0,30}csib|plejád"),
    ("goncol", ((1, 1), (12, 31)),
     "Göncölszekér: a Nagy Medve hét fényes csillaga, amelyet a régiek szekérnek láttak. A monda szerint Göncöl, a "
     "bölcs táltos szekere, aki gyógyító füvekkel járta a világot. Egész évben látszik az északi égen.",
     r"göncöl"),
    ("hadak_utja", ((1, 1), (12, 31)),
     "Hadak útja: a Tejút régi magyar neve. A székely monda szerint ezen az égi úton vágtat vissza Csaba királyfi "
     "seregével, ha a székelyek bajban vannak. A Tejút az Ikrek és a Nyilas csillagképén is átvonul.",
     r"hadak útj|csaba királyfi|tejút"),
    ("kaszas", ((11, 1), (3, 31)),
     "Kaszás csillagai: az Orion övének három fényes csillaga egy sorban – a régiek három kaszásnak látták, akik az "
     "égi réten kaszálnak. Téli estéken a déli égen ragyog, a Bika és az Ikrek csillagkép szomszédságában.",
     r"kaszás"),
    ("esthajnal", ((1, 1), (12, 31)),
     "Esthajnalcsillag: a Vénusz régi magyar neve – hol este, napnyugta után, hol hajnalban ragyog a legfényesebben. "
     "Ő a Bika és a Mérleg uralkodó bolygója, a szerelem és a szépség csillaga.",
     r"esthajnal|hajnalcsillag"),
]

_TAGS_TRADITION = "#hagyomány"
# Braeuche mit festem Tag: an diesem Tag gehoeren sie dem ersten Reel (groesste Reichweite)
EXAKT = {"luca": (12, 13), "tamas": (12, 21)}


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFC", s or "").lower()
    return re.sub(r"[^\wáéíóöőúüű ]", " ", s)


def _im_zeitraum(tag: date, von: tuple, bis: tuple) -> bool:
    t = (tag.month, tag.day)
    return von <= t <= bis if von <= bis else (t >= von or t <= bis)


def sternsage_fuer(tag: date) -> tuple | None:
    """Jeden 2. Tag eine Sternsage fürs erste Reel (rotierend, nur solche, die zur Jahreszeit am Himmel stehen)."""
    if tag.toordinal() % 2:
        return None
    passend = [s for s in STERNSAGEN if _im_zeitraum(tag, *s[1])]
    return passend[(tag.toordinal() // 2) % len(passend)] if passend else None


def braeuche_fuer(tag: date) -> list[tuple]:
    return [b for b in BRAEUCHE if _im_zeitraum(tag, *b[1]) and b[0] != "szuletesnap"]


PLAETZE = ["post", "reel", "story", "reel2"]


def zuteilung(tag: date) -> dict[str, dict]:
    """Je Eintrag ein eigener Brauch oder ein eigenes Sprichwort (nie zweimal am Tag). Braeuche der Saison zuerst
    fuer Feed-Post und erstes Reel; was nicht reicht, bekommt ein Sprichwort."""
    rnd = random.Random(f"hagyomany-{tag.isoformat()}")
    braeuche = braeuche_fuer(tag)
    rnd.shuffle(braeuche)
    braeuche.sort(key=lambda b: EXAKT.get(b[0]) != (tag.month, tag.day))      # Tag des Brauchs zuerst (stabil)
    sprichwoerter = SPRICHWOERTER[:]
    rnd.shuffle(sprichwoerter)
    out: dict[str, dict] = {}
    sage = sternsage_fuer(tag)
    if sage and not any(EXAKT.get(b[0]) == (tag.month, tag.day) for b in braeuche):
        out["reel"] = {"art": "brauch", "key": sage[0], "text": "Sternsage – " + sage[2]}
    for platz in ("reel", "post", "story", "reel2"):
        if platz in out:
            continue
        if braeuche and platz in ("post", "reel", "reel2") and (platz != "reel2" or len(braeuche) > 2):
            b = braeuche.pop(0)
            out[platz] = {"art": "brauch", "key": b[0], "text": b[2]}
        else:
            out[platz] = {"art": "sprichwort", "key": sprichwoerter[0], "text": sprichwoerter.pop(0)}
    return {k: out[k] for k in PLAETZE}


def text(tag: date) -> str:
    z = zuteilung(tag)
    namen = {"post": "Feed-Post", "reel": "erstes Reel", "story": "Story", "reel2": "zweites Reel"}
    zeilen = ["UNGARISCHE TRADITION (Pflicht in jedem Eintrag): verbinde den Himmel mit EINEM bekannten Brauch "
              "(népszokás) oder Sprichwort (közmondás) – heute ist jedem Eintrag eines fest zugeteilt, keines doppelt. "
              "Sprichwörter WÖRTLICH und vollständig, in „…” gesetzt; Bräuche nur so, wie sie hier beschrieben sind "
              "(nichts dazu erfinden). Wer einen Brauch nutzt, nimmt #hagyomány in die Hashtags. Nie „A jó szó fél egészség“ "
              "oder andere wenig bekannte Sprüche."]
    for platz in PLAETZE:
        e = z[platz]
        zeilen.append(f"- {namen[platz]}: " + (f"Sprichwort „{e['text']}”" if e["art"] == "sprichwort" else f"Brauch – {e['text']}"))
    return "\n".join(zeilen)


def finde(t: str) -> dict[str, list[str]]:
    n = _norm(t)
    sw = [s for s in SPRICHWOERTER if _norm(s).strip() in n]
    br = [b[0] for b in BRAEUCHE + STERNSAGEN if re.search(b[3], t or "", re.IGNORECASE)]
    return {"sprichwort": sw, "brauch": br}


def _sichtbar(post: dict) -> str:
    sk = post.get("skript") or {}
    teile = [post.get("titel"), post.get("untertitel"), post.get("text"), sk.get("hook")] + list(sk.get("einblendungen") or [])
    teile += [f.get("text") for f in post.get("_folien") or [] if isinstance(f, dict)]
    return "\n".join(str(x) for x in teile if x)


def _tags(post: dict) -> list[str]:
    h = post.get("hashtags")
    return [t.lower() for t in (h.split() if isinstance(h, str) else list(h or []))]


_MONDAS = re.compile(r"(?:közmondás|szólás|régi (?:magyar )?mondás|ahogy (?:a )?(?:régiek|nagyanyáink|öregek) mondták)"
                     r"[^„\"\n]{0,40}[„\"]([^”\"\n]{4,90})[”\"]", re.IGNORECASE)


def befunde(post: dict, sprache: str) -> list[str]:
    if sprache != "hu" or post.get("art") not in ("post", "reel"):
        return []
    t = _sichtbar(post)
    f = finde(t)
    out = []
    for v in VERBOTEN:
        if _norm(v).strip() in _norm(t):
            out.append(f"{FORMAT}: Sprichwort „{v}” ist zu wenig bekannt – nimm eines aus der Liste")
    for m in _MONDAS.finditer(t):
        zitat = _norm(m.group(1)).strip()
        if not any(_norm(s).strip() in zitat or zitat in _norm(s) for s in SPRICHWOERTER):
            out.append(f"{FORMAT}: „{m.group(1)}” ist kein Sprichwort aus der Liste der bekannten – nur diese verwenden")
    if not f["sprichwort"] and not f["brauch"]:
        out.append(f"{FORMAT}: keine ungarische Tradition – verbinde den Himmel mit dem zugeteilten Brauch oder Sprichwort")
    if f["brauch"] and [b for b in f["brauch"] if b != "szuletesnap"] and _TAGS_TRADITION not in _tags(post):
        out.append(f"{FORMAT}: Brauch im Text – {_TAGS_TRADITION} gehört in die Hashtags")
    return out


def tages_befunde(posts: list[dict]) -> dict[int, list[str]]:
    """Gleiches Sprichwort / gleicher Brauch in zwei Eintraegen desselben Tages -> der spaetere bekommt einen Befund."""
    gesehen: dict[str, int] = {}
    out: dict[int, list[str]] = {}
    for i, p in enumerate(posts):
        f = finde(_sichtbar(p))
        for key in f["sprichwort"] + f["brauch"]:
            if key in gesehen and gesehen[key] != i:
                out.setdefault(i, []).append(f"{FORMAT}: „{key}” steht heute schon in einem anderen Eintrag – "
                                             "nimm den zugeteilten Brauch bzw. ein anderes Sprichwort")
            gesehen.setdefault(key, i)
    return out
