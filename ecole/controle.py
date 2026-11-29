"""Contrôle du site généré avant publication : la mise à jour automatique échoue (et ne publie rien) si un compteur
ne concorde plus, si un extrait garde des restes de WordPress, si un texte officiel n'a pas de source ou si une note
interne est visible.

Usage : python -m ecole.controle          (code de sortie 1 et liste des problèmes en cas d'erreur)
"""
from __future__ import annotations

import html
import json
import re
import sys
from pathlib import Path

from .site import CONTENUS, CYCLES, DOCS, load_textes

RESTES_WP = re.compile(r"est apparu en premier sur|appeared first on|\[(\.\.\.|…)\]|\bPlus$|Lire la suite|"
                       r"pas d['’]extrait|\s,|^Protégé\s*:", re.I)


# dans un titre, « plus » final est normal (« … et plus ») : on ne cherche que les vrais restes
RESTES_TITRE = re.compile(r"est apparu en premier sur|appeared first on|\[(\.\.\.|…)\]|\s,|^Protégé\s*:", re.I)


def _stat(page: str, libelle: str) -> int | None:
    """Valeur d'une case de statistiques (« <b>903</b><span>activités</span> »)."""
    m = re.search(r"<b[^>]*>(\d+)</b><span>" + re.escape(html.escape(libelle)), page)
    return int(m.group(1)) if m else None


def controler(docs: Path = DOCS, contenus: Path = CONTENUS) -> list[str]:
    pb: list[str] = []
    lire = lambda n: (docs / n).read_text(encoding="utf-8")  # noqa: E731
    cartes = json.loads(lire("activites.json"))
    act, acc, prog, circ = lire("activites.html"), lire("index.html"), lire("programmes.html"), lire("circulaires.html")

    # activités : total, cycles + non classées, sites suivis
    if _stat(act, "activités") != len(cartes):
        pb.append(f"page Activités : {_stat(act, 'activités')} annoncées, {len(cartes)} dans activites.json")
    if _stat(acc, "activités d'enseignants") != len(cartes):
        pb.append(f"accueil : {_stat(acc, "activités d'enseignants")} activités annoncées, {len(cartes)} réelles")
    for c in list(CYCLES) + [0]:
        attendu = sum(1 for x in cartes if (c in x["c"] if c else not x["c"]))
        m = re.search(rf"href='activites.html#c{c}'><b>[^<]+</b><span>[^<]*· (\d+) activités", acc)
        if not m or int(m.group(1)) != attendu:
            pb.append(f"accueil : tuile du cycle {c or 'non classé'} = {m and m.group(1)}, attendu {attendu}")
    avec_cycle = sum(1 for x in cartes if x["c"])
    if avec_cycle + sum(1 for x in cartes if not x["c"]) != len(cartes):
        pb.append("activités : classées + non classées ≠ total")
    sites_filtre = len(re.findall(r"<option value='[^']+'>", act.split("id='src'", 1)[1].split("</select>", 1)[0]))
    if _stat(act, "sites suivis") != sites_filtre:
        pb.append(f"page Activités : {_stat(act, 'sites suivis')} sites suivis annoncés, {sites_filtre} dans le filtre")
    for x in cartes:
        if RESTES_WP.search(x["x"]) or RESTES_TITRE.search(x["t"]):
            pb.append(f"extrait à nettoyer ({x['s']}) : « {x['t'][:60]} »")

    # programmes : le compteur = programmes distincts du tableau « Ma classe aujourd'hui »
    distincts = len(set(re.findall(r"<tr data-prog='([^']+)'", prog)))
    if _stat(prog, "programmes appliqués") != distincts:
        pb.append(f"page Programmes : {_stat(prog, 'programmes appliqués')} annoncés, {distincts} dans le tableau")

    # textes officiels : une source pour chacun
    for t in load_textes(contenus):
        if not t.get("lien") and not t.get("sans_lien"):
            pb.append(f"texte sans source : {t['id']}")

    # notes internes et formulations à ne pas publier
    for nom, html in (("accueil", acc), ("activités", act), ("programmes", prog), ("circulaires", circ)):
        if re.search(r"contenus/|\.toml\b", html):
            pb.append(f"page {nom} : note interne visible (contenus/… ou .toml)")
        if "prévu s’applique" in html or "prévu s'applique" in html:
            pb.append(f"page {nom} : formulation « prévu s'applique »")
    return pb


def main() -> int:
    pb = controler()
    for p in pb:
        print("PROBLÈME :", p)
    print("Contrôle du site :", "OK" if not pb else f"{len(pb)} problème(s)")
    return 1 if pb else 0


if __name__ == "__main__":
    sys.exit(main())
