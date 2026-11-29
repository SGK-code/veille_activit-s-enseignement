"""Tests du site « Classe clé en main » : statuts calculés par date, découverte d'activités et de sites."""
from __future__ import annotations

import json

from ecole import decouverte as dec
from ecole.seances import COMPETENCES, DOMAINES, check_seances, liees, load_seances
from ecole.site import (CONTENUS, build, check, etat_niveau, load_programmes, load_textes, statut_programme,
                        statut_texte)

TODAY = "2026-11-29"


def rss(items: list[tuple[str, str, str]], title: str = "Blog", extra: str = "") -> str:
    """items : (titre, lien, date RFC 822)"""
    body = "".join(f"<item><title>{t}</title><link>{l}</link><pubDate>{d}</pubDate>"
                   f"<description><![CDATA[<p>Une séquence pour la classe. {extra}</p>]]></description></item>"
                   for t, l, d in items)
    return f"<?xml version='1.0' encoding='UTF-8'?><rss version='2.0'><channel><title>{title}</title>{body}</channel></rss>"


RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel><title>Blog</title>
<item><title>Les fractions au CE1 &#8211; séquence</title><link>https://ex.fr/fractions</link>
<pubDate>Wed, 25 Nov 2026 18:55:43 +0000</pubDate><category><![CDATA[Maths]]></category>
<description><![CDATA[<p>Une séquence complète pour découvrir les fractions avec des bandes de papier.</p>
<p>L'article Les fractions est apparu en premier sur Blog.</p>]]></description>
<content:encoded><![CDATA[<p>Voir aussi <a href="https://www.amie.fr/maths">le blog d'Amie</a>.</p>]]></content:encoded></item>
<item><title>Tables de multiplication &#8211; 4ème &#8211; Parcours 1</title><link>https://ex.fr/4e</link>
<pubDate>Wed, 25 Nov 2026 10:00:00 +0000</pubDate><description>Automatismes</description></item>
<item><title>Nous recrutons un volontaire</title><link>https://ex.fr/job</link>
<pubDate>Wed, 25 Nov 2026 10:00:00 +0000</pubDate></item>
<item><title>Vieil article</title><link>https://ex.fr/old</link><pubDate>Mon, 15 Aug 2016 21:02:49 +0200</pubDate></item>
</channel></rss>"""

ATOM = """<?xml version="1.0" encoding="utf-8"?><feed xmlns="http://www.w3.org/2005/Atom"><title>Atom</title>
<entry><title>Comptines et motricité en petite section</title><link rel="alternate" href="https://at.fr/a"/>
<updated>2026-11-20T08:00:00Z</updated><summary>Des idées pour la salle de motricité.</summary></entry></feed>"""

AMIE = rss([("Lecture CP : les sons", "https://amie.fr/1", "Mon, 23 Nov 2026 10:00:00 +0000"),
            ("Rituel de calcul CE1", "https://amie.fr/2", "Mon, 16 Nov 2026 10:00:00 +0000"),
            ("Album en maternelle", "https://amie.fr/3", "Mon, 09 Nov 2026 10:00:00 +0000")], title="Le blog d'Amie")
PUB = rss([("Meilleur aspirateur 2026", "https://pub.fr/1", "Mon, 23 Nov 2026 10:00:00 +0000"),
           ("Comparatif des robots cuiseurs", "https://pub.fr/2", "Mon, 16 Nov 2026 10:00:00 +0000"),
           ("Bons plans voyage", "https://pub.fr/3", "Mon, 09 Nov 2026 10:00:00 +0000")], title="Pub")


def fake_web(pages: dict[str, str]):
    def fetcher(url: str) -> bytes:
        if url not in pages:
            raise ConnectionError(f"404 {url}")
        return pages[url].encode()
    return fetcher


def sources_file(tmp_path, extra: str = "") -> object:
    p = tmp_path / "sources.toml"
    p.write_text(f"{extra}\n[[source]]\nnom = \"Blog\"\nsite = \"https://ex.fr/\"\nflux = \"https://ex.fr/feed/\"\n"
                 "cycles = [2]\n", encoding="utf-8")
    return p


# --------------------------------------------------------------------------- contenus
def test_contenus_valides():
    progs, textes = load_programmes(), load_textes()
    assert check(progs, textes) == []
    ids = {t["id"] for t in textes}
    assert {"remplacement-haut-rhin-2026", "titulaires-secteur-haut-rhin-2026"} <= ids
    assert statut_texte(next(t for t in textes if t["id"] == "remplacement-haut-rhin-2026"), TODAY) == "en-vigueur"


def test_check_detecte_les_erreurs():
    bad = [{"id": "p", "titre": "t", "cycle": 2, "discipline": "d", "reference": "r", "resume": "x",
            "application": [{"niveaux": [], "date": "2026-09-01"}]}]
    errors = check(bad + bad, [])
    assert any("double" in e for e in errors) and any("phase" in e for e in errors)


# --------------------------------------------------------------------------- statuts
def test_statut_texte_selon_la_date():
    t = {"effet": "2026-09-01", "fin": "2027-09-01"}
    assert statut_texte(t, "2026-06-01") == "a-venir"
    assert statut_texte(t, TODAY) == "bientot"
    assert statut_texte(t, "2027-09-01") == "abroge"
    assert statut_texte({"effet": "2013-02-21"}, TODAY) == "en-vigueur"
    assert statut_texte({"effet": "2020-01-01", "fin": "2030-01-01"}, TODAY) == "en-vigueur"


def test_programme_par_niveau():
    hg = {"application": [{"niveaux": ["CP"], "date": "2026-09-01"}, {"niveaux": ["CE1", "CE2"], "date": "2027-09-01"}]}
    old = {"application": [{"niveaux": ["CP", "CE1", "CE2"], "date": "2016-09-01"}],
           "fin": [{"niveaux": ["CP"], "date": "2026-09-01"}, {"niveaux": ["CE1", "CE2"], "date": "2027-09-01"}]}
    assert etat_niveau(hg, "CP", TODAY) == "en-vigueur"
    assert etat_niveau(hg, "CE1", TODAY) == "a-venir"
    assert etat_niveau(hg, "CM1", TODAY) is None
    assert etat_niveau(old, "CP", TODAY) == "abroge"
    assert etat_niveau(old, "CE2", TODAY) == "bientot"
    assert statut_programme(old, TODAY) == "bientot"
    assert statut_programme(old, "2027-09-02") == "abroge"
    assert statut_programme(hg, "2026-06-01") == "a-venir"


def test_vrais_textes_au_29_novembre_2026():
    textes = {t["id"]: t for t in load_textes()}
    assert statut_texte(textes["circulaire-rentree-2026"], TODAY) == "bientot"
    assert statut_texte(textes["circulaire-rentree-2027"], TODAY) == "a-venir"
    assert statut_texte(textes["ppms-2023"], TODAY) == "en-vigueur"
    assert statut_texte(textes["sorties-1999"], TODAY) == "abroge"


# --------------------------------------------------------------------------- lecture et classement
def test_parse_rss_et_atom():
    items = dec.parse_feed(RSS)
    assert [i["lien"] for i in items] == ["https://ex.fr/fractions", "https://ex.fr/4e", "https://ex.fr/job",
                                          "https://ex.fr/old"]
    assert items[0]["titre"] == "Les fractions au CE1 – séquence"
    assert items[0]["date"] == "2026-11-25" and items[0]["categories"] == ["Maths"]
    assert items[0]["liens"] == ["https://www.amie.fr/maths"]
    assert dec.feed_title(RSS) == "Blog"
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


# --------------------------------------------------------------------------- historique et nouveaux sites
def test_historique_pagine_puis_deux_pages_par_semaine():
    calls = []
    page1 = rss([("CP lecture 1", "https://ex.fr/a", "Mon, 23 Nov 2026 10:00:00 +0000")])
    page2 = rss([("CP lecture 2", "https://ex.fr/b", "Mon, 16 Nov 2025 10:00:00 +0000")])

    def fetcher(url):
        calls.append(url)
        return {"https://ex.fr/feed/": page1, "https://ex.fr/feed/?paged=2": page2,
                "https://ex.fr/feed/?paged=3": page2}.get(url, page1).encode()  # la page 3 répète la 2 : on s'arrête

    src = {"nom": "Blog", "site": "https://ex.fr/", "flux": "https://ex.fr/feed/"}
    assert len(dec.lire_source(src, 15, fetcher, sleep=lambda *_: None)) == 2
    assert calls == ["https://ex.fr/feed/", "https://ex.fr/feed/?paged=2", "https://ex.fr/feed/?paged=3"]


def test_evaluer_un_site():
    ok, _, cycles = dec.evaluer(dec.parse_feed(AMIE), TODAY)
    assert ok and cycles == [1, 2]
    assert not dec.evaluer(dec.parse_feed(PUB), TODAY)[0]
    vieux = AMIE.replace("2026", "2024")
    assert dec.evaluer(dec.parse_feed(vieux), TODAY)[1] == "pas d'article depuis un an"


def test_run_decouvre_un_nouveau_site_et_respecte_les_exclusions(tmp_path):
    web = {
        "https://ex.fr/feed/": RSS,
        "https://ex.fr/": "<a href='https://pub.fr/promo'>pub</a><a href='https://www.facebook.com/x'>fb</a>",
        "https://amie.fr/": "<link rel='alternate' type='application/rss+xml' href='https://amie.fr/feed/'>",
        "https://amie.fr/feed/": AMIE,
        "https://pub.fr/feed/": PUB,
    }
    store = tmp_path / "web.json"
    quiet = {"log": lambda *_: None, "sleep": lambda *_: None}
    r = dec.run(TODAY, store_path=store, sources_path=sources_file(tmp_path), fetcher=fake_web(web), **quiet)
    data = json.loads(store.read_text(encoding="utf-8"))
    assert [s["nom"] for s in data["sites_auto"]] == ["Le blog d'Amie"]
    assert data["sites_auto"][0]["flux"] == "https://amie.fr/feed/"
    assert "pub.fr" in data["rejetes"] and "facebook.com" not in data["rejetes"]
    assert r["sources"]["Le blog d'Amie"]["ok"] and {it["source"] for it in data["items"]} == {"Blog", "Le blog d'Amie"}
    assert all("liens" not in it for it in data["items"])

    # deuxième passage : rien de neuf, le site refusé n'est pas retesté
    r2 = dec.run("2026-12-07", store_path=store, sources_path=sources_file(tmp_path), fetcher=fake_web(web), **quiet)
    assert r2["nouvelles"] == 0 and r2["sites_auto"] == 1

    # l'utilisateur exclut le site découvert : il disparaît avec ses activités
    excl = sources_file(tmp_path, 'exclure_sites = ["https://amie.fr/"]')
    dec.run("2026-12-14", store_path=store, sources_path=excl, fetcher=fake_web(web), **quiet)
    data = json.loads(store.read_text(encoding="utf-8"))
    assert data["sites_auto"] == [] and {it["source"] for it in data["items"]} == {"Blog"}


def test_site_en_panne_n_arrete_pas_le_reste(tmp_path):
    p = sources_file(tmp_path)
    p.write_text(p.read_text(encoding="utf-8")
                 + '[[source]]\nnom = "En panne"\nsite = "https://ko.fr/"\nflux = "https://ko.fr/feed/"\n',
                 encoding="utf-8")
    r = dec.run(TODAY, store_path=tmp_path / "w.json", sources_path=p, fetcher=fake_web({"https://ex.fr/feed/": RSS}),
                log=lambda *_: None, sleep=lambda *_: None, chercher_sites=False)
    assert r["sources"]["En panne"]["ok"] is False and r["sources"]["Blog"]["ok"] and r["nouvelles"] == 1


# --------------------------------------------------------------------------- génération
def test_build_site(tmp_path):
    web = tmp_path / "web.json"
    web.write_text(json.dumps({"maj": TODAY, "sources": {"Blog": {"ok": True, "articles": 1}},
                               "sites_auto": [{"nom": "Blog", "site": "https://ex.fr", "ajoute_le": TODAY}], "items": [
        {"id": "a", "titre": "Les fractions au CE1", "lien": "https://ex.fr/f", "source": "Blog",
         "site": "https://ex.fr", "date": "2026-11-25", "trouve_le": TODAY, "niveaux": ["CE1"],
         "cycles": [2], "matieres": ["Mathématiques"], "extrait": "Une séquence."}]}), encoding="utf-8")
    docs = tmp_path / "docs"
    (docs / "activites").mkdir(parents=True)
    (docs / "veille.html").write_text("ancienne page", encoding="utf-8")
    res = build(docs, TODAY, web_path=web)
    assert res["activites"] == 1
    for name in ("index.html", "activites.html", "programmes.html", "circulaires.html"):
        assert (docs / name).stat().st_size > 1000
    assert not (docs / "veille.html").exists() and not (docs / "activites").exists()
    home = (docs / "index.html").read_text(encoding="utf-8")
    assert "Les fractions au CE1" in home and "Nouveau" in home and "Veille" not in home
    act = (docs / "activites.html").read_text(encoding="utf-8")
    assert "découvert le" in act and "Répartition par matière" in act
    circ = (docs / "circulaires.html").read_text(encoding="utf-8")
    assert "Bientôt obsolète" in circ and "brigade départementale" in circ and "Bas-Rhin" not in circ


# --------------------------------------------------------------------------- découvrir le monde et séances
def test_decouvrir_le_monde():
    src = {"nom": "Blog", "site": "https://ex.fr", "cycles": [1, 2, 3]}

    def mats(titre: str) -> list[str]:
        return dec.classer({"titre": titre, "lien": "https://ex.fr/x", "categories": []}, src)["matieres"]

    assert "Découvrir le monde" in mats("QLM CE1 : le cycle de vie de la grenouille")
    assert "Découvrir le monde" in mats("Les saisons en moyenne section")
    assert "Découvrir le monde" in mats("Les animaux de la ferme GS")              # sciences en cycle 1
    assert "Découvrir le monde" in mats("Rituel tour du monde au CM2")             # mot-clé explicite
    assert "Découvrir le monde" not in mats("Le corps humain au CM1")             # sciences de cycle 3
    assert "Sciences" not in mats("Ma programmation annuelle CE1")                # programmation = progression


def test_seances_valides_et_classees_par_competence():
    seances = load_seances(CONTENUS)
    progs = {p["id"] for p in load_programmes()}
    assert check_seances(seances, progs) == []
    assert len(seances) >= 130
    assert {s["domaine"] for s in seances} <= set(DOMAINES)
    ddm = [s for s in seances if s["domaine"] == "Découvrir le monde"]
    assert {s["cycle"] for s in ddm} == {1, 2} and len(ddm) >= 20
    assert {s["competence_travaillee"] for s in ddm} == {
        c for c, (d, _) in COMPETENCES.items() if d == "Découvrir le monde"}
    bad = [{**seances[0], "competence_travaillee": "Calculer"}, {**seances[0], "niveaux": ["CM2"]}]
    errors = check_seances(bad, progs)
    assert any("relève du domaine" in e for e in errors) and any("hors du cycle" in e for e in errors)


def test_activites_liees_a_une_seance():
    seance = {"id": "s", "titre": "Le glaçon qui disparaît", "cycle": 2, "niveaux": ["CE1"],
              "domaine": "Découvrir le monde", "competence_travaillee": "Explorer la matière et les objets"}

    def item(titre, cycles, matieres, date="2026-01-01"):
        return {"titre": titre, "cycles": cycles, "matieres": matieres, "niveaux": [], "date": date}

    items = [item("Les états de l'eau", [2], ["Sciences"]),
             item("Fabriquer des glaçons colorés", [2], ["Découvrir le monde"], "2020-01-01"),
             item("Décos à l'eau", [2], ["Arts"]),                  # pas le bon domaine
             item("L'eau en maternelle", [1], ["Sciences"])]        # pas le bon cycle
    assert [i["titre"] for i in liees(seance, items)] == ["Fabriquer des glaçons colorés", "Les états de l'eau"]


def test_build_seances(tmp_path):
    web = tmp_path / "web.json"
    web.write_text(json.dumps({"maj": TODAY, "sources": {}, "items": [
        {"id": "a", "titre": "QLM : de quoi la graine a besoin", "lien": "https://ex.fr/g", "source": "Blog",
         "site": "https://ex.fr", "date": "2026-11-25", "trouve_le": TODAY, "niveaux": ["CE1"], "cycles": [2],
         "matieres": ["Sciences", "Découvrir le monde"], "extrait": ""}]}), encoding="utf-8")
    docs = tmp_path / "docs"
    (docs / "seances").mkdir(parents=True)
    (docs / "seances" / "ancienne-fiche.html").write_text("x", encoding="utf-8")
    res = build(docs, TODAY, web_path=web)
    assert res["seances"] >= 130
    assert not (docs / "seances" / "ancienne-fiche.html").exists()
    page = (docs / "seances.html").read_text(encoding="utf-8")
    assert "Découvrir le monde" in page and "Se repérer dans le temps" in page and "Calculer" in page
    fiche = (docs / "seances" / "c2-germination.html").read_text(encoding="utf-8")
    assert "Compétence travaillée" in fiche and "QLM : de quoi la graine a besoin" in fiche
    home = (docs / "index.html").read_text(encoding="utf-8")
    assert "seances.html#d-decouvrir-le-monde" in home
