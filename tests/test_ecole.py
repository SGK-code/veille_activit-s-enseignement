"""Tests de l'espace enseignant : contenus, statuts calculés par date, découverte d'activités sur le web."""
from __future__ import annotations

import json

from ecole import decouverte as dec
from ecole.site import (build, check, etat_niveau, load_activites, load_programmes, load_textes, statut_programme,
                        statut_texte)

RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel><title>Blog</title>
<item><title>Les fractions au CE1 &#8211; séquence</title><link>https://ex.fr/fractions</link>
<pubDate>Wed, 25 Nov 2026 18:55:43 +0000</pubDate><category><![CDATA[Maths]]></category>
<description><![CDATA[<p>Une séquence complète pour découvrir les fractions avec des bandes de papier.</p>
<p>L'article Les fractions est apparu en premier sur Blog.</p>]]></description></item>
<item><title>Tables de multiplication &#8211; 4ème &#8211; Parcours 1</title><link>https://ex.fr/4e</link>
<pubDate>Wed, 25 Nov 2026 10:00:00 +0000</pubDate><description>Automatismes</description></item>
<item><title>Nous recrutons un volontaire</title><link>https://ex.fr/job</link>
<pubDate>Wed, 25 Nov 2026 10:00:00 +0000</pubDate></item>
<item><title>Vieil article</title><link>https://ex.fr/old</link><pubDate>Mon, 15 Aug 2016 21:02:49 +0200</pubDate></item>
</channel></rss>"""

ATOM = """<?xml version="1.0" encoding="utf-8"?><feed xmlns="http://www.w3.org/2005/Atom"><title>Atom</title>
<entry><title>Comptines et motricité en petite section</title><link rel="alternate" href="https://at.fr/a"/>
<updated>2026-11-20T08:00:00Z</updated><summary>Des idées pour la salle de motricité.</summary></entry></feed>"""


# --------------------------------------------------------------------------- contenus
def test_contenus_valides():
    acts, progs, textes = load_activites(), load_programmes(), load_textes()
    assert check(acts, progs, textes) == []
    assert len(acts) >= 100
    # chaque cycle a au moins une activité dans chaque grand domaine de son programme
    for cycle, mini in ((1, 7), (2, 10), (3, 10)):
        assert len({a["domaine"] for a in acts if a["cycle"] == cycle}) >= mini
    progs_ids = {p["id"] for p in progs}
    assert all(a.get("programme") in progs_ids for a in acts if a.get("programme"))


def test_check_detecte_les_erreurs():
    bad = [{"id": "x", "titre": "t", "cycle": 2, "niveaux": ["GS"], "domaine": "d", "competence": "c",
            "duree": "1", "objectif": "o", "deroulement": ["a"]}]
    errors = check(bad + bad, [], [])
    assert any("hors du cycle" in e for e in errors)
    assert any("double" in e for e in errors)


# --------------------------------------------------------------------------- statuts
def test_statut_texte_selon_la_date():
    t = {"effet": "2026-09-01", "fin": "2027-09-01"}
    assert statut_texte(t, "2026-06-01") == "a-venir"
    assert statut_texte(t, "2026-08-31") == "a-venir"
    assert statut_texte(t, "2026-11-29") == "bientot"       # fin dans moins d'un an
    assert statut_texte(t, "2027-09-01") == "abroge"
    assert statut_texte({"effet": "2013-02-21"}, "2026-11-29") == "en-vigueur"
    assert statut_texte({"effet": "2020-01-01", "fin": "2030-01-01"}, "2026-11-29") == "en-vigueur"


def test_programme_par_niveau():
    hg = {"application": [{"niveaux": ["CP"], "date": "2026-09-01"}, {"niveaux": ["CE1", "CE2"], "date": "2027-09-01"}]}
    old = {"application": [{"niveaux": ["CP", "CE1", "CE2"], "date": "2016-09-01"}],
           "fin": [{"niveaux": ["CP"], "date": "2026-09-01"}, {"niveaux": ["CE1", "CE2"], "date": "2027-09-01"}]}
    today = "2026-11-29"
    assert etat_niveau(hg, "CP", today) == "en-vigueur"
    assert etat_niveau(hg, "CE1", today) == "a-venir"
    assert etat_niveau(hg, "CM1", today) is None
    assert etat_niveau(old, "CP", today) == "abroge"
    assert etat_niveau(old, "CE2", today) == "bientot"
    assert statut_programme(old, today) == "bientot"
    assert statut_programme(old, "2027-09-02") == "abroge"
    assert statut_programme(hg, "2026-06-01") == "a-venir"


def test_vrais_textes_au_29_novembre_2026():
    textes = {t["id"]: t for t in load_textes()}
    today = "2026-11-29"
    assert statut_texte(textes["circulaire-rentree-2026"], today) == "bientot"
    assert statut_texte(textes["circulaire-rentree-2027"], today) == "a-venir"
    assert statut_texte(textes["ppms-2023"], today) == "en-vigueur"
    assert statut_texte(textes["sorties-1999"], today) == "abroge"


# --------------------------------------------------------------------------- découverte sur le web
def test_parse_rss_et_atom():
    items = dec.parse_feed(RSS)
    assert [i["lien"] for i in items] == ["https://ex.fr/fractions", "https://ex.fr/4e", "https://ex.fr/job",
                                          "https://ex.fr/old"]
    assert items[0]["titre"] == "Les fractions au CE1 – séquence"
    assert items[0]["date"] == "2026-11-25"
    assert items[0]["categories"] == ["Maths"]
    atom = dec.parse_feed(ATOM)
    assert atom[0]["lien"] == "https://at.fr/a" and atom[0]["date"] == "2026-11-20"


def test_classement():
    src = {"nom": "Blog", "site": "https://ex.fr", "cycles": [2]}
    items = {i["lien"]: i for i in dec.parse_feed(RSS)}
    c = dec.classer(items["https://ex.fr/fractions"], src)
    assert c["niveaux"] == ["CE1"] and c["cycles"] == [2] and "Mathématiques" in c["matieres"]
    assert dec.classer(items["https://ex.fr/4e"], src) is None          # collège : écarté
    assert dec.classer(items["https://ex.fr/job"], src) is None         # recrutement : écarté
    pm = dec.classer(dec.parse_feed(ATOM)[0], src)
    assert pm["niveaux"] == ["PS"] and pm["cycles"] == [1] and "Musique" in pm["matieres"]
    assert dec.niveaux_de("Un carré de 15 cm de côté") == []           # centimètres, pas CM1-CM2
    assert dec.niveaux_de("Un problème par jour pour les CM") == ["CM1", "CM2"]
    assert dec.niveaux_de("Ce que les élèves de GS savent") == ["GS"]
    assert "Histoire-géographie" not in dec.matieres_de("[Histoire de l'art] Oeuvre du jour")
    assert dec.extrait("<p>Une séquence.</p><p>L'article X est apparu en premier sur Blog.</p>") == "Une séquence."


def test_run_fusionne_sans_doublon(tmp_path):
    sources = tmp_path / "sources.toml"
    sources.write_text('[[source]]\nnom = "Blog"\nsite = "https://ex.fr"\nflux = "https://ex.fr/feed"\ncycles = [2]\n'
                       '[[source]]\nnom = "En panne"\nsite = "https://ko.fr"\nflux = "https://ko.fr/feed"\n',
                       encoding="utf-8")
    store = tmp_path / "web.json"

    def fetcher(url):
        if "ko.fr" in url:
            raise ConnectionError("hors ligne")
        return RSS.encode()

    r1 = dec.run("2026-11-29", store_path=store, sources_path=sources, fetcher=fetcher, log=lambda *_: None)
    assert r1["nouvelles"] == 1 and r1["sources"]["En panne"]["ok"] is False
    r2 = dec.run("2026-12-06", store_path=store, sources_path=sources, fetcher=fetcher, log=lambda *_: None)
    assert r2["nouvelles"] == 0
    data = json.loads(store.read_text(encoding="utf-8"))
    assert len(data["items"]) == 1 and data["items"][0]["trouve_le"] == "2026-11-29"
    assert data["items"][0]["extrait"].startswith("Une séquence complète")


# --------------------------------------------------------------------------- génération
def test_build_site(tmp_path):
    web = tmp_path / "web.json"
    web.write_text(json.dumps({"maj": "2026-11-29", "sources": {"Blog": {"ok": True, "articles": 1}}, "items": [
        {"id": "a", "titre": "Les fractions au CE1", "lien": "https://ex.fr/f", "source": "Blog",
         "site": "https://ex.fr", "date": "2026-11-25", "trouve_le": "2026-11-29", "niveaux": ["CE1"],
         "cycles": [2], "matieres": ["Mathématiques"], "extrait": "Une séquence."}]}), encoding="utf-8")
    docs = tmp_path / "docs"
    res = build(docs, "2026-11-29", web_path=web)
    assert res["activites"] >= 100 and res["web"] == 1
    for page in ("index.html", "activites.html", "programmes.html", "circulaires.html", "sur-le-web.html"):
        assert (docs / page).stat().st_size > 1000
    assert len(list((docs / "activites").glob("*.html"))) == res["activites"]
    home = (docs / "index.html").read_text(encoding="utf-8")
    assert "Les fractions au CE1" in home and "Nouveau" in home
    circ = (docs / "circulaires.html").read_text(encoding="utf-8")
    assert "Bientôt obsolète" in circ and "Circulaire de rentrée 2027" in circ
    # une fiche retirée des contenus disparaît du site
    (docs / "activites" / "fiche-supprimee.html").write_text("x", encoding="utf-8")
    build(docs, "2026-11-29", web_path=web)
    assert not (docs / "activites" / "fiche-supprimee.html").exists()
