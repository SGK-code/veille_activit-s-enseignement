"""Tests de bout en bout avec une fausse API Légifrance et un faux LLM (aucun appel réseau).

La fausse API simule une chronologie de versions d'articles (passées, actuelles, futures) :
la table des matières à une date D renvoie les versions applicables à D, comme Légifrance.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

import pytest

from veille.code_diff import diff_snapshots, extract_articles, parse_article
from veille.config import Config, LLMProvider
from veille.jorf import extract_search_results, text_content
from veille.llm import LLM
from veille.main import run
from veille.report import split_article_summaries
from veille.textutil import lf_date, word_diff_text

FAR = "2999-01-01"


def ms(iso: str) -> int:
    return int(datetime.fromisoformat(iso).replace(tzinfo=timezone.utc).timestamp() * 1000)


def base_timeline() -> dict[str, list[tuple[str, str, str]]]:
    """num -> [(id, début, fin)] ; 1 200 articles en vigueur depuis 2020."""
    return {f"L{1000 + i}": [(f"LEGIARTI{i:012d}", "2020-01-01", FAR)] for i in range(1, 1201)}


def scenario() -> dict:
    t = base_timeline()
    # réforme en deux étapes : L1004 change au 1er janvier 2027 puis au 1er janvier 2028
    t["L1004"] = [("LEGIARTI000000000004", "2020-01-01", "2027-01-01"),
                  ("LEGIARTI600000000004", "2027-01-01", "2028-01-01"),
                  ("LEGIARTI700000000004", "2028-01-01", FAR)]
    # abrogation différée de L1005 au 1er janvier 2027
    t["L1005"] = [("LEGIARTI000000000005", "2020-01-01", "2027-01-01")]
    # création différée au 1er juin 2027
    t["L6000-1"] = [("LEGIARTI500000000001", "2027-06-01", FAR)]
    # modification publiée et applicable le 14 novembre 2026 (pas annoncée à l'avance)
    t["L1001"] = [("LEGIARTI000000000001", "2020-01-01", "2026-11-14"),
                  ("LEGIARTI900000000001", "2026-11-14", FAR)]
    return t


TEXTS = {
    "LEGIARTI000000000001": "Le salarié bénéficie d'un entretien professionnel tous les deux ans.",
    "LEGIARTI900000000001": "Le salarié bénéficie d'un entretien de parcours professionnel tous les quatre ans.",
    "LEGIARTI000000000004": "Le délai est de quinze jours.",
    "LEGIARTI600000000004": "Le délai est de un mois.",
    "LEGIARTI700000000004": "Le délai est de deux mois.",
    "LEGIARTI000000000005": "Dispositif supprimé au 1er janvier 2027.",
    "LEGIARTI500000000001": "Un nouveau dispositif de reconversion est créé.",
}


class FakePiste:
    def __init__(self, timeline: dict, toc_dates: bool = True):
        self.timeline = timeline
        self.toc_dates = toc_dates
        self.calls: list[str] = []

    def code_toc(self, text_id, date):
        self.calls.append(f"toc:{date}")
        arts = []
        for num, versions in self.timeline.items():
            for vid, start, end in versions:
                if start <= date < end:
                    node = {"id": vid, "num": num, "etat": "VIGUEUR" if end == FAR else "MODIFIE"}
                    if self.toc_dates:
                        node.update(dateDebut=ms(start), dateFin=ms(end))
                    arts.append(node)
        return {"title": "Code du travail", "sections": [
            {"id": "LEGISCTA000000000001", "title": "Partie législative", "sections": [
                {"id": "LEGISCTA000000000002", "title": "Livre III : La formation professionnelle",
                 "articles": arts + [{"id": "LEGIARTI888888888888", "num": "L9999-1", "etat": "ABROGE"}]}]}]}

    def get_article(self, article_id):
        self.calls.append(f"art:{article_id}")
        for num, versions in self.timeline.items():
            for vid, start, end in versions:
                if vid == article_id:
                    return {"article": {
                        "id": vid, "num": num, "texteHtml": f"<p>{TEXTS.get(vid, 'Texte ' + vid)}</p>",
                        "dateDebut": ms(start), "dateFin": ms(end), "etat": "VIGUEUR",
                        "articleVersions": [{"id": v, "dateDebut": ms(s), "dateFin": ms(e), "etat": "VIGUEUR"}
                                            for v, s, e in versions],
                        "lienModifications": [{"textTitle": f"Loi n° 2026-99 (version du {start})",
                                               "datePubliTexte": ms(start)}]
                        + ([{"textTitle": "Ordonnance n° 2026-7 (abrogation)", "linkType": "ABROGE",
                             "datePubliTexte": ms("2026-10-01")}] if vid == "LEGIARTI000000000005" else [])}}
        raise KeyError(article_id)

    def search_jorf(self, phrase, start, end, page=1, page_size=100):
        return {"totalResultNumber": 2, "results": [
            {"nature": "DECRET", "datePublication": ms("2026-11-10"),
             "titles": [{"id": "JORFTEXT000099999999", "cid": "JORFTEXT000099999999",
                         "title": "Décret n° 2026-1 relatif à l'entretien de parcours professionnel"}]},
            {"nature": "ARRETE", "titles": [{"cid": "JORFTEXT000011111111",
                                              "title": "Arrêté portant nomination au cabinet du ministre"}]},
        ]}

    def get_jorf_text(self, cid):
        return {"title": "Décret n° 2026-1", "nor": "MTRD2600001D",
                "notice": "<p>Publics concernés : employeurs. Objet : entretien de parcours.</p>",
                "articles": [{"num": "1", "content": "<p>L'article R. 6315-1 du code du travail est modifié.</p>"}]}


class FakeLLM(LLM):
    def __init__(self):
        super().__init__([LLMProvider("fake", "http://x", "k", "m")], max_calls=50)
        self.prompts: list[str] = []

    def chat(self, system, user, max_tokens=1500):
        self.calls += 1
        self.prompts.append(user)
        assert "UNIQUEMENT" in system
        nums = re.findall(r"^## Article (\S+)", user, flags=re.M)
        if nums:
            return "\n".join(f"### Article {n}\n- **Changement** : test {n}.\n- **Impact** : Moyen." for n in nums)
        if "Rédige la fiche" in user:
            return "**Objet** : entretien de parcours.\n**Impact** : Fort."
        return "- Point clé de test."


@pytest.fixture
def cfg(tmp_path):
    return Config(
        piste_client_id="x", piste_client_secret="y", piste_sandbox=False, code_id="LEGITEXT000006072050",
        providers=[], focus="un service RH", jorf_phrases=["code du travail"], jorf_exclude=["portant nomination"],
        max_llm_calls=50, max_article_changes=300, smtp_host=None, smtp_port=465, smtp_user=None,
        smtp_password=None, mail_to=[], mail_from=None, site_url="https://exemple.github.io/veille",
        future_horizon_days=1095, reminder_days=7,
        data_dir=tmp_path / "data", reports_dir=tmp_path / "reports", docs_dir=tmp_path / "docs",
    )


def test_unitaires():
    p = FakePiste(scenario())
    today = extract_articles(p.code_toc("x", "2026-11-20"), at_date="2026-11-20")
    assert "L9999-1" not in today and "L6000-1" not in today
    assert today["L1004"]["id"] == "LEGIARTI000000000004"  # version actuelle gardée même si état MODIFIE
    assert today["L1001"]["path"].endswith("La formation professionnelle")
    future = extract_articles(p.code_toc("x", "2029-11-19"), at_date="2029-11-19")
    changes = diff_snapshots(today, future)
    assert [(c["kind"], c["num"]) for c in changes] == [
        ("modifié", "L1004"), ("créé", "L6000-1"), ("abrogé", "L1005")]
    # sans dates dans la table des matières, on se fie aux états
    nodates = extract_articles(FakePiste(scenario(), toc_dates=False).code_toc("x", "2026-11-20"))
    assert nodates["L1004"]["id"] == "LEGIARTI000000000004" and "L9999-1" not in nodates

    assert lf_date(ms("2026-01-01")) == "2026-01-01"
    assert lf_date(ms(FAR)) is None  # 2999 = « pas de fin »
    assert word_diff_text("quinze jours", "un mois") == "[-quinze jours-]{+un mois+}"
    art = parse_article(p.get_article("LEGIARTI600000000004"))
    assert art["texte"] == "Le délai est de un mois." and art["date_debut"] == "2027-01-01"
    assert [v["date_debut"] for v in art["versions"]] == ["2020-01-01", "2027-01-01", "2028-01-01"]
    assert split_article_summaries("### Article L1001\nA\n### Article L6323-99\nB") == {"L1001": "A", "L6323-99": "B"}
    items = extract_search_results(p.search_jorf("x", "a", "b"))
    assert len(items) == 2 and items[0]["date"] == "2026-11-10"
    content, meta = text_content(p.get_jorf_text("x"))
    assert "Publics concernés" in content and "Article 1 :" in content and meta["nor"] == "MTRD2600001D"


def test_bout_en_bout(cfg):
    piste = FakePiste(scenario())

    # Jour 1 : photo de référence + état des lieux de tout ce qui est déjà programmé
    r1 = run(cfg, piste, FakeLLM(), today="2026-11-13", send=False)
    assert r1["baseline"] and r1["changes"] == 0 and r1["jorf"] == 1
    assert r1["upcoming_new"] == 5  # L1001 (14/11), L1004 ×2 étapes, L1005, L6000-1
    md1 = (cfg.reports_dir / "2026-11-13.md").read_text(encoding="utf-8")
    assert "Article L1004 — modification le 1er janvier 2027" in md1
    assert "Article L1004 — modification le 1er janvier 2028" in md1
    assert "Article L1005 — abrogation le 1er janvier 2027" in md1
    assert "Ordonnance n° 2026-7 (abrogation)" in md1
    assert "Article L6000-1 — création le 1er juin 2027" in md1
    cal = (cfg.docs_dir / "a-venir.html").read_text(encoding="utf-8")
    assert cal.index("Novembre 2026") < cal.index("Janvier 2027") < cal.index("Juin 2027") < cal.index("Janvier 2028")
    # l'étape 2028 est comparée à l'étape 2027, pas à la version actuelle
    html1 = (cfg.docs_dir / "rapports" / "2026-11-13.html").read_text(encoding="utf-8")
    assert "<del>un</del><ins>deux</ins> mois" in html1
    assert "<del>quinze jours.</del><ins>un mois.</ins>" in html1

    # Jour 2 : L1001 entre en vigueur -> modifié aujourd'hui, et marqué « annoncé le 13/11 »
    r2 = run(cfg, piste, FakeLLM(), today="2026-11-14", send=False)
    assert (r2["changes"], r2["upcoming_new"], r2["jorf"]) == (1, 0, 0)
    md2 = (cfg.reports_dir / "2026-11-14.md").read_text(encoding="utf-8")
    assert "Article L1001 — modifié" in md2 and "annoncé le 2026-11-13" in md2

    # Jour 3 : rien de nouveau -> pas de rapport, aucun appel article (cache)
    before = len(piste.calls)
    r3 = run(cfg, piste, FakeLLM(), today="2026-11-15", send=False)
    assert r3["report"] is None and r3["upcoming_total"] == 4
    assert all(c.startswith("toc:") for c in piste.calls[before:])

    # Jour 4 : J-5 avant le 1er janvier -> rappels pour L1004 (étape 1) et L1005, une seule fois
    r4 = run(cfg, piste, FakeLLM(), today="2026-12-27", send=False)
    assert r4["reminders"] == 2
    md4 = (cfg.reports_dir / "2026-12-27.md").read_text(encoding="utf-8")
    assert "Rappels" in md4 and "dans 5 jours" in md4
    assert run(cfg, piste, FakeLLM(), today="2026-12-28", send=False)["reminders"] == 0

    # Jour 5 : 1er janvier 2027 -> les changements s'appliquent, le calendrier se vide d'autant
    r5 = run(cfg, piste, FakeLLM(), today="2027-01-01", send=False)
    assert r5["changes"] == 2
    md5 = (cfg.reports_dir / "2027-01-01.md").read_text(encoding="utf-8")
    assert md5.count("annoncé le 2026-11-13") == 2
    cal5 = (cfg.docs_dir / "a-venir.html").read_text(encoding="utf-8")
    assert "2 échéance(s)" in cal5 and "Juin 2027" in cal5 and "Janvier 2028" in cal5


def test_report_et_annulation(cfg):
    """Une échéance retirée de Légifrance (report, annulation) disparaît du calendrier ;
    une nouvelle date est annoncée comme un nouveau changement."""
    t = scenario()
    piste = FakePiste(t)
    run(cfg, piste, FakeLLM(), today="2026-11-13", send=False)
    t["L6000-1"] = [("LEGIARTI500000000002", "2027-09-01", FAR)]  # création reportée au 1er septembre
    r = run(cfg, piste, FakeLLM(), today="2026-11-14", send=False)
    assert r["upcoming_new"] == 1
    cal = (cfg.docs_dir / "a-venir.html").read_text(encoding="utf-8")
    assert "Septembre 2027" in cal and "Juin 2027" not in cal


def test_sans_llm_et_sans_horizon(cfg):
    cfg.future_horizon_days = 0
    piste = FakePiste(scenario())
    run(cfg, piste, LLM([]), today="2026-11-13", send=False)
    r = run(cfg, piste, LLM([]), today="2026-11-14", send=False)
    assert r["llm_calls"] == 0 and r["changes"] == 1 and r["upcoming_new"] == 0
    assert "Pas de synthèse disponible" in (cfg.reports_dir / "2026-11-14.md").read_text(encoding="utf-8")
    assert not any(c == "toc:2029-11-13" for c in piste.calls)


def test_rythme_hebdomadaire(cfg):
    """Un passage chaque lundi : chaque rappel part une seule fois, 1 à 2 semaines avant l'échéance,
    et rien n'est perdu entre deux passages."""
    from datetime import date, timedelta

    cfg.reminder_days = 14
    piste = FakePiste(scenario())
    lundis = [(date(2026, 11, 16) + timedelta(weeks=i)).isoformat() for i in range(9)]  # 16/11 -> 11/01
    results = {d: run(cfg, piste, FakeLLM(), today=d, send=False) for d in lundis}

    assert results["2026-11-16"]["baseline"] and results["2026-11-16"]["upcoming_new"] == 4
    rappels = {d: r["reminders"] for d, r in results.items() if r["reminders"]}
    assert rappels == {"2026-12-21": 2}  # échéances du 1er janvier : rappel à J-11, une seule fois
    assert results["2027-01-04"]["changes"] == 2  # L1004 (étape 1) et L1005 appliqués, vus le lundi suivant
    md = (cfg.reports_dir / "2027-01-04.md").read_text(encoding="utf-8")
    assert "modifiés depuis la dernière veille" in md and md.count("annoncé le 2026-11-16") == 2
    assert sum(1 for r in results.values() if r["report"]) == 3  # 16/11, 21/12, 04/01 : pas de rapport vide
