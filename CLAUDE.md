# Soraya-Agent

Der vollständige Projektüberblick (alle Repos, Regeln, offene Punkte) steht in
`CLAUDE.md` im Repo `Attila0604/soraya-web`. Kurz für dieses Repo:

- FastAPI auf Railway, Dashboard „Content Studio“ = `dashboard.html` (HTTP-Basic-Login).
- Module: `tagesplan.py` + `redaktion.py` (Tagesplan, Formate, Qualitätsprüfung), `medien.py` / `reel.py` /
  `paket.py` (Bilder, Reels, Wochenpaket), `posten.py` + `meta.py` / `tiktok.py` / `linkedin.py` (automatisch posten;
  LinkedIn = persönliches Profil, Zugang 60 Tage ohne Verlängerung), `wirkung.py` + `cockpit.py`
  (Zahlen-Cockpit `/wirkung/cockpit`, Wochenbericht `/wirkung/wochenbericht`, nur gemerkte Zahlen, 5 Min. Cache),
  `auswertung.py` (Unterreiter Plattformen/Lernen + „Soraya erkennt“: Erkenntnis-Karten ohne KI, „Übernehmen“ füllt nur das
  Posten-Formular aus, speichert nie),
  `research_agent.py` (Zielgruppen), `db.py` (Tabellen werden in `init_db()` angelegt/erweitert).
- Tagesplan je Sprache: Feed-Post, 2 Reels (zweites = `meta.reel_nr = 2`, Platz `reel2`, eigene Uhrzeit), Story –
  aus einem Claude-Aufruf. `posten.platz()`/`sprache_fuer()` und `platzVon()`/`spracheFuer()` im Dashboard gleich halten.
- TikTok bekommt eine eigene Reel-Fassung (`paket.rendere_tiktok`, `reel.erstelle(..., tiktok=True)`): nur Hook + 1 Zeile,
  kurze Endkarte (~7–9 s), **stille** Tonspur – Attila legt in der TikTok-App einen Sound dazu.
- Reel-Musik (`musik.py`, ab `reel-12`): echte Instrument-Aufnahmen (CC0, `klaenge/*.opus` + `index.json`, Quellen in
  `klaenge/QUELLEN.md`, neu bauen mit `tools/klaenge_bauen.py`), 4 Stile nach Thema (`stil_fuer`), je Post-ID eigenes Stück.
  `reel.musik_fuer()` fällt ohne Klang-Bank auf die alte `reel.klang` zurück.
- Instagram: Feed-Post nur Mo/Mi/Fr als Karussell (`posten.KARUSSELL_TAGE`), sonst als Reel aus den Folien
  (`posten.als_diashow`, `paket.rendere_diashow`, `reel.diashow`; Folien mit `video=True` ohne „Wischen“). Facebook bleibt Karussell.
- Pinterest (`pinterest.py`): Feed-Post (Titelbild) + Story werden Pins, je Sprache eine Pinnwand, Link auf Landingpage bzw.
  Zeichen-Seite (`ziel_link`), Zugang 30 Tage mit Refresh. Railway `PINTEREST_APP_ID`/`PINTEREST_APP_SECRET`, bis „Standard access“
  `PINTEREST_SANDBOX=1` (Pins nicht öffentlich) + `PINTEREST_SANDBOX_TOKEN` (App-Seite → „Generate token“ → Sandbox; der OAuth-Zugang gilt dort nicht). Rückruf `/pinterest/rueckruf`, eigener Haken Standard AUS.
  Seit 07.11.: Reels als Video-Pins (`pinterest.poste_video`), Pins zu genau einem Zeichen auf einer Pinnwand je Zeichen
  (`pinnwand_zeichen`), Zusatz-Pins in `pin_extras.py` + Tabelle `soraya_pins` (Karussell-Folien 2/4/6 h nach dem Titel-Pin,
  20:30 ein Sternzeichen-Pin aus `inhalte/zeichen_pins.json`, neu bauen mit `tools/zeichen_pins_bauen.py ../soraya-landing`);
  ihre Zahlen zählen zum Feed-Post.
- Feste Text-Prüfungen im Tagesplan (`tagesplan.tageszeit_befunde`, `stil_befunde`, `zeichen_befunde`, `redaktion` „Leerer Hook“)
  lösen einen Korrekturdurchgang aus, ohne das Posten zu blockieren. Reels nennen immer Sternzeichen (2. Reel = Drei-Zeichen-Check
  „Name, Name, Name: Aussage“). Facebook-Text = Hook + Kommentar-Frage (`posten.fb_kurz`), 6 Hashtags. Tagesplan und
  Lektorat mit `effort="high"`; Lektorat prüft auch, ob der Hook zum Rest passt.
- Rad/Raster-Reels (woche, stopp) zeigen Hook + genau die 12 Zeichen-Zeilen (`reel.texte`, ab `reel-33`; vorher fielen bei Zusatzzeilen die Fische heraus).
- Reels ab `reel-18` ohne Umlaufbahn und Sternbild; Neumond ab `reel-35` als junge Sichel (10 %) mit Erdschein + goldenem Schein mit feinen Strahlen (`reel._neumond_kranz`) – die dunkle Scheibe wirkte wie ein Loch.
- Sonntags ist das 2. Reel das **App-Reel** (`tagesplan.app_funktion`/`app_reel_text`, `meta.app_reel`): weiter Drei-Zeichen-Check,
  führt aber zu einer App-Funktion (wöchentlich wechselnd). Reel-Schlussbild ab `reel-22` mit Zeile „Google Play: Soraya Astro“.
  „Heute“ zeigt die Zeile „Gestern: Aufrufe · neue Follower · neue Konten“ (`/wirkung/gestern`, `cockpit.gestern`).
- 2. Reel wechselt das Format je Wochentag (`tagesplan.REEL2_FORMATE`, `meta.reel_format`, ab `reel-25`): Mo Deine Woche in einem Wort (Sternzeichen-Rad, ab `reel-26`) ·
  Di 3 Glückspilze (Platz 3/2/1) · Mi Ritual für 3 Zeichen (Kerzenschein) · Do Elemente-Check (3 Zeichen eines Elements) ·
  Fr Stopp bei deinem Zeichen (12 Zeichen im Raster) · Sa Wähl eine Karte (1/2/3, Karten drehen sich um) · So App-Reel.
  Medaillons ab `reel-26` mit Goldring, Lichtpunkten, drehendem Ring + Funken am aktiven Zeichen (`reel._medaillon`). Jedes Format endet mit einer spielerischen Antwort-Frage (🍀, 🕯️, 🔥🌍💨💧, ✅/❌, 1/2/3).
- Ausblick ab `reel-27` (`reel.ausblick`, `posten.reel_ausblick`): Endkarte und Facebook/Instagram-Text der Reels nennen das
  nächste Format („Ma este: …“ beim 1. Reel, „Holnap: …“ beim 2.) + „kövess, hogy ne maradj le“ (vor den Hashtags 4–6).
  Neu-/Vollmond mit Zeichen (`himmel.mondereignis_zeichen`, Sonnenlänge) – Prompt warnt, Mond heute ≠ Vollmond-Zeichen.
- Farbwelten ab `reel-28`/`reel-30` (`reel.welt`, `reel.Szene`, `reel.akzent_fuer`): Welt nach Element des Hook-Zeichens
  (feuer/erde/luft/wasser), Voll-/Neumond mitternacht, Formate fest (`FORMAT_WELT`); Szene nebel/polarlicht/galaxie/staub;
  je Reel GENAU EIN Effekt (strahlen, schleier, wellen, funken, kometen) – Wunsch Attila „Abwechslung, nicht zu viel“.
  Immer: atmender Hintergrund, Impuls+Zoom bei neuem Satz, Schlüsselwort in Gold.
- Echte Videos ab `reel-31` (`stock.py`, Pixabay oder Pexels, nur Motive ohne Menschen): nur wenn Railway `PIXABAY_API_KEY`
  (Pexels gibt seit 24.11. keine neuen Schlüssel aus) bzw. `PEXELS_API_KEY` gesetzt;
  `STOCK_ANTEIL` (Standard 0.5) = Anteil der Reels, gleichmäßig verteilt (`stock.soll_echt`: bei 0.5 jeden Tag genau eines
  der beiden Reels, abwechselnd); Plan-Version `reel.PLAN_V` (ältere Pläne werden neu bestimmt), fehlgeschlagene Suche wird nicht gespeichert; Video abgedunkelt + in der Farbwelt getönt, langsamer Zoom,
  Text tiefer (1400), kein gezeichnetes Motiv, nur ruhige Effekte. Cache `STOCK_DIR` (/tmp/soraya-stock). Fehler → gezeichnete Szene (wird ab `reel-34` NICHT zwischengespeichert, nächster Abruf versucht es neu; `stock.beste_datei` nimmt ~1080p statt 4K, alte `_large`-Links werden auf `_medium` umgelenkt).
- Hintergrund je Reel FEST (`reel.hintergrund_plan`/`hintergrund_merken`, `meta.hintergrund` = art video|gezeichnet, welt, szene,
  effekt, video{id,quelle,link,thema}): beim Speichern im Tagesplan bzw. spätestens beim ersten Video festgelegt; Content Studio
  zeigt „🎬 Echtes Video (…) · Original ansehen ↗“ bzw. „✨ Gezeichnet · Welt · Szene · Effekt“. `meta.hintergrund` zählt nicht
  zum Video-Fingerabdruck (`paket._fingerabdruck`).
- Selbst hochgeladene Facebook-Reels („Lade ich selbst hoch“, seit 18.11.) – ab 05.12. `posten.facebook_reels_abgleichen`
  (alle 6 h und bei „Facebook-Zahlen jetzt holen“): liest `/{seite}/video_reels`, ordnet über den Text (Titel/Hook/erste
  Zeile, Tag −1…+4) unseren Reels zu (`fb_reels_zuordnen` → `db.merke_extern_gepostet`, sofort gemessen); nicht
  zuordenbare Reels werden mit Aufrufen gemerkt (Einstellung `facebook_reels`) und zählen wie TikTok-Eigenvideos bei
  Facebook mit (`cockpit.tiktok_extra` liefert jetzt beide, Feld `plattform`). Vorher blieb „Erreicht“ flach.
- Reels auf DE/EN nur freitags (`tagesplan.reels_heute`, Railway `REELS_WOECHENTLICH`, Standard `de,en`, leer = täglich);
  an den anderen Tagen nur Feed-Post + Story (spart Kosten). Ungarisch (Facebook) immer mit 2 Reels.
- Kommentare (`kommentare.py`, Tabelle `soraya_kommentare`, `/kommentare`, „Heute“ → „Kommentare auf Facebook“): liest die
  Kommentare der Facebook-Beiträge der letzten 4 Tage (Recht pages_read_user_content), Antwort-Vorschläge auf Knopfdruck
  (ein Claude-Aufruf für bis zu 10, effort low, gemerkt). Soraya antwortet NICHT selbst (bräuchte pages_manage_engagement).
- Anleitung neu aufgebaut (25.11., Wunsch Attila „zu viele Sprach- und Denkfehler“): `tagesplan.SYSTEM_PROMPT` kurz (~6.000 statt 17.500
  Zeichen) mit fester Rangfolge WAHR > LOGISCH > NATÜRLICHE SPRACHE > VERSTÄNDLICH > POSITIV; Erzählform und Lebensphasen
  nicht mehr im Auftrag. Lektorat/Neufassung bekommen die Himmelsdaten (`lektorat.pruefen(..., fakten)`) und prüfen
  Sprache UND Logik. Neue Regeln nur, wenn wirklich nötig – lieber eine bestehende schärfen.
- Astrologie genau (09.12., Auftrag Attila „erfundene Aspekte“): Engine `/sky` liefert `ereignisse` (`himmelsereignisse.py`:
  Winkel Orbis 1,5° bzw. Mond 4° mit exakter Uhrzeit Budapest, Mond-Aspekte des Tages, Phasen 16 Tage, Zeichenwechsel,
  Stationen 30 Tage; vorher bis 8° Orbis → „Mars és Jupiter összefog“). `astro_pruefung.himmelsdaten_text` = HIMMELSDATEN-Block
  in `himmel.als_text` (Auftrag + Lektorat), `himmel._phase_genau` nennt „Neumond“ nur am exakten Tag. `astro_pruefung.befunde`
  (Code): zwei Planeten + Winkel-Wort ohne passenden echten Winkel, „ma újhold/telihold“ am falschen Tag, „ritka“ beim Mond →
  Befund `Astrologie` (hart → Korrekturdurchgang). Geburtsplaneten („Holdad“, „dein Mond“) werden nicht geprüft.
- Stil/Format (09.12., Auftrag Attila): Prompt-Abschnitt „WAS WIRKT“ (Beobachtung + Bruch „Egyet kivéve.“, Auflösung erst in der
  letzten Einblendung, Alltagsbilder, keine Floskeln/Mini-Rituale), echte Schlussfrage ohne Köder (`redaktion.KOMMENTAR_FRAGEN`,
  Index 0/1 = Zeichen-Fragen nur bei mehreren Zeichen, `ein_zeichen`), erstes Reel genau 3 Einblendungen ≤ ~60 Zeichen, Zahl im
  Hook → nummeriert. Code: `stil_pruefung.befunde` (Floskel, Köder, „Link a bióban“, Doppel-Suffix, „írd le egy“, Einblendungen)
  + `stil_pruefung.feinschliff` (hu: „–“, „…”, Monate klein, passzol, egy kicsivel). Hashtags 3–5 mit `#soraya`, ohne TikTok-Tags,
  Mondphasen-Tag nur beim Mond-Thema (`posten.marke_und_filter`, Facebook 5). App-Hinweis nur jeden 2. Tag
  (`tagesplan.cta_heute`/`cta_regel`, hu-Text `sprachen.APP_HINWEIS` „Regisztráció”-Knopf / Google Play). Themen-Pool
  `inhalte/themen.json` + `themen.py` (feste Anlässe Dez.: Mikulás, „A fény visszatér“ 15./17./19.12., Napforduló, Telihold
  Szenteste, Silvester; Idee höchstens alle 14 Tage, `meta.themen_idee`), Tipp-Sperre 7 Tage (`themen.TIPPS`). 2. Reel mit EINEM
  Zeichen (Rätsel, Titkos képesség): stärkstes Zeichen, das 5 Tage nicht dran war. Cormorant mit Versalziffern (`medien._Versalziffern`, lnum, `bild-12`),
  12-Zeichen-Reels: letzte Zeile ≥ 2 s (`reel-36`). Testlauf ohne Speichern: `/tagesplan/probe` (`probelauf.py`, 1–2 Tage, ca. 0,40 $ je Tag). Einen Eintrag allein neu schreiben: Bearbeiten → „✨ Nur diesen neu schreiben“ (`tagesplan.neu_schreiben`, `/content/{id}/neu`, gleicher Auftrag über `tagesplan._auftrag`, ~0,10 $).
- Nachmittag-Reel neu (09.12., Wunsch Attila: Drei-Zeichen-Formate und Karten liefen schwach; das MORGEN-Reel bleibt immer die
  napi üzenet und bekommt keine Themen-Idee): `REEL2_FORMATE` Mo woche · Di raetsel („Egyet kivéve“) · Mi wissen (Mythos) · Do titok
  (Titkos képesség) · Fr stopp · Sa kapcsolat (Beziehungen) · So App-Reel; feste Anlässe aus `inhalte/themen.json` (`themen.anlass`)
  ersetzen an ihrem Tag das Format (`reel2_format` → "anlass"). Themen-Idee nur fürs 2. Reel, passend zum Format (`THEMEN_FORMATE`).
  Titel/Playlists in `reel.REEL2_TITEL` und `dashboard.html PLAYLIST` (`reel-37`).
- Alle Reels mit echtem Video (13.12., Wunsch Attila): `STOCK_ANTEIL` Standard jetzt 1 (Railway-Variable überschreibt), Suchbegriffe
  je Jahreszeit und Farbwelt (`stock.SAISON_SUCHEN`, `stock.saison` nach Tag des Reels: Winter Dez–Feb …), `meta.hintergrund.video.thema`
  z. B. „Galaxie · Winter“; `reel.PLAN_V = 3` (ältere Pläne neu bestimmt), `reel-38`.
- „🔄 Anderes Video“ im Video-Dialog (15.12., Wunsch Attila): `POST /medien/{id}/anderes-video` → `reel.anderes_video` (nächster Treffer,
  nicht das bisherige, `meta.hintergrund.versatz`/`frueher`), verwirft das fertige Video (`db.loesche_medien`). Keine doppelten Videos:
  `db.benutzte_video_ids` (21 Tage) wird bei jeder Auswahl ausgeschlossen (`stock.waehle(..., ausschliessen, versatz)`).
- Keine KI-Videos (16.12.: Facebook schränkte ein Reel ein, „realistische KI-Inhalte ohne Label“): `stock.ist_ki_treffer` sortiert
  Pixabay-Treffer mit KI-Stichwörtern aus, `reel.PLAN_V = 4`; ältere ungepostete Video-Pläne werden per `stock.ist_ki` (Pixabay `id=`)
  geprüft – echte Videos bleiben, KI-Videos werden neu gewählt und das fertige Reel verworfen (`hintergrund_merken`).
- Mond-Emoji (19.12., Wunsch Attila nach Meta-Seitenassistent: „Írj egy 🌕-t“ brachte 342 Kommentare): NUR am Tag des exakten
  Voll-/Neumonds (`himmel.mondtag`) bekommt der Auftrag `tagesplan.mond_emoji_text` (Beispiele `MOND_EMOJI`) und
  `stil_pruefung.befunde(..., mondtag=True)` lässt „írj egy 🌕/🌑“ durch. Andere Emojis/Tage bleiben Köder.
- Sternsagen + Hook (21.12., Fiastyúk-Reel 88.000 Aufrufe/209 Shares): `hagyomany.STERNSAGEN` (Fiastyúk, Göncölszekér, Hadak útja,
  Kaszás, Esthajnalcsillag, nur zur passenden Jahreszeit) – jeden 2. Tag fürs erste Reel (`sternsage_fuer`). `tagesplan.hook_wie_text`:
  erste Videozeile = erster neugieriger Satz des Post-Texts (endet auf ?/…, nennt ein Zeichen, ≤110 Zeichen; feste Format-Hooks bleiben).
  `stock.ist_mensch_treffer` sortiert Pixabay-Videos mit Menschen-Stichwörtern aus.
- Nur Ungarisch (22.12., Wunsch Attila: andere Sprachen bringen nichts, kosten KI): `tagesplan.nur_ungarisch_einmal` stellt beim Start
  EINMAL um, danach gilt die Auswahl unter „Heute“ → „Sprachen“. Abgewählt = nicht erstellt und nicht neu eingeplant
  (`posten.aktive_sprachen`); der Knopf „Jetzt erstellen“ schaltet abgewählte Sprachen nicht mehr heimlich wieder ein.
- Abo-Bereich (16.12., Facebook-Abos ab 5.000 Followern): `abo.py`, „Heute“ → „Abo – nur für Abonnenten“, `/abo` (GET/POST),
  `/abo/stand`. Formate woche/monat (+ Numerologie „A hónap száma“, Zahlen im Code)/ritual/traum/frage (Eingabe aus Kommentaren),
  nur auf Knopfdruck (~0,15 $). Gespeichert mit `quelle='abo'` ohne Datum: nie im Plan (`db.lade_posts`), nie automatisch gepostet
  (`posten.planen`), Bild mit Etikett „Csak előfizetőknek“ ohne Werbe-Knopf. Attila postet selbst mit „Nur für Abonnenten“.
- Abo professionell (25.12., Wunsch Attila): eigene Seite `view-abo` (PC: Reiter „Abo“, Handy: Zeile in „Heute“) mit Kalender / Beiträge / Vorlagen.
  `abo.kalender` = feste Termine (So Woche, 1. Monat, Neu-/Vollmond aus `ephemeris.mondphasen`, 2. Mi Traum, 4. Mi Fragen) mit Stand
  offen/faellig/fertig/gepostet; Beiträge gehören über `meta.abo_tag` zum Termin, jeder Termin lässt sich vorher schreiben (`datum` in POST /abo).
  `meta.abo_gepostet` = Attilas Merker (`/abo/{id}/gepostet`, Status bleibt Entwurf). Woche/Monat bekommen den Himmel des GANZEN Zeitraums
  (`abo.zeitraum_himmel`), `abo.befunde` prüft vor dem Zeigen (12 Zeichen, Länge, Winkel, Links, heikel) → einmal gezielt verbessern.
  Bilder in `abo_bild.py` (je Format eigenes Motiv, Woche mit 4 Folien à 3 Zeichen aus `meta.abo_zeichen`), Ankündigungsbild `/abo/ankuendigung.jpg`.
- Reel-Text nie abgeschnitten (`reel-40`, 25.12.): Kopfzeile über dem Text nur bei echten Zeichen-Namen (`reel.zeichen_kopf`), sonst bleibt der
  ganze Satz im umbrochenen Text; Kopfzeile wird bei Bedarf kleiner (`_kopf_schrift`).
- „Heute“ aufgeräumt (22.12., Paket 3): oben „Deine Aufgaben“ (Heute/Morgen; Morgen-/Nachmittag-Reel, selbst hochgeladene Plätze, Kommentare,
  fälliger Abo-Beitrag) zum Abhaken (`/aufgaben`, Einstellung `aufgaben`, 14 Tage; ändert keinen Post, gepostet = automatisch erledigt).
  Zeitplan, Wochenbericht, TikTok-Text und Tagesplan zugeklappt in `#mehrHeute` (öffnet sich bei Posting-Fehler). Befunde in kurzen Worten
  (`hinweisKurz`, Original hinter „Mehr“). Auswahllisten zeigen nur aktive Sprachen (`setzeSprachen`). Hashtags überall 3–5.
- Goldene 3D-Medaillons (27.12., Wunsch Attila): `bild3d/<ari…pis>.webp` (eigene Blender-Bilder, gleich wie Webseite) über `medien.zeichen_3d` in Feed,
  Abo und Reels (`bild-13`, `abo-2`, `reel-41`); fehlt die Datei, wird wie früher gezeichnet.
- Themen Jänner/Februar (27.12.): `inhalte/themen.json` mit mind. 12 Ideen je Nachmittag-Format und Anlässen bis 18.02. (Serie „2027 a jegyed szerint“);
  `jahr` = Anlass nur in diesem Jahr, Ideen-Sperre 60 Tage, danach wird wiederholt statt ohne Idee geschrieben.
- **Tagesplan-Automatik und automatisches Posten stehen AUS** – nur Attila schaltet sie ein.
- Tests: siehe `tests/README.md` (nie gegen die echte Datenbank laufen lassen).
- 3D-Elemente (29.12., `reel-43`): `bild3d/elemente/<fire|earth|air|water>.webp` + `-bewegt.webp` (Blender, wie in der App),
  `medien.element_3d()` / `element_3d_bewegt()`; der Elemente-Check (2. Reel, Do) zeigt das bewegte Element über seinem Namen.
  Szene: `soraya-landing/tools/blender/elemente.py`.
