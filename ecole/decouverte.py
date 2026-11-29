"""Découverte automatique des activités publiées par des enseignants sur leurs sites.

Chaque semaine, on lit le flux RSS public de chaque site listé dans contenus/sources.toml, on garde les
articles récents, on devine leur niveau (PS… CM2), leur cycle et leur matière à partir du titre, des
catégories et du résumé, puis on les enregistre dans data/activites_web.json. La page « Sur le web » du
site les affiche avec un lien vers l'article de l'auteur (on ne copie qu'un court extrait).

Usage : python -m ecole.decouverte            (lit les flux, met à jour le fichier et régénère le site)
        python -m ecole.decouverte --test      (affiche ce qui serait trouvé, sans rien enregistrer)
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
import tomllib
import unicodedata
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "contenus" / "sources.toml"
STORE = ROOT / "data" / "activites_web.json"
USER_AGENT = "ClasseCleEnMain/1.0 (veille pedagogique ; lecture des flux RSS publics)"
MAX_AGE_DAYS = 365      # on ignore les articles plus anciens
MAX_ITEMS = 1000        # taille maximale du fichier
EXTRAIT = 280           # longueur maximale de l'extrait affiché

NIVEAUX = ["PS", "MS", "GS", "CP", "CE1", "CE2", "CM1", "CM2"]
CYCLE_DE = {"PS": 1, "MS": 1, "GS": 1, "CP": 2, "CE1": 2, "CE2": 2, "CM1": 3, "CM2": 3}

# Motifs appliqués au texte sans accents et en minuscules
_NIV_RX = [
    (re.compile(r"\b(tps|ps)\b|petite section"), ["PS"]),
    (re.compile(r"\bms\b|moyenne section"), ["MS"]),
    (re.compile(r"\bgs\b|grande section"), ["GS"]),
    (re.compile(r"\bcp\b|cours preparatoire"), ["CP"]),
    (re.compile(r"\bce1\b"), ["CE1"]),
    (re.compile(r"\bce2\b"), ["CE2"]),
    (re.compile(r"\bcm1\b"), ["CM1"]),
    (re.compile(r"\bcm2\b"), ["CM2"]),
    # « les CM » = CM1-CM2, mais pas « 15 cm » (centimètres)
    (re.compile(r"(?<!\d)(?<!\d )\bcm\b(?![12])(?! ?[x×²])"), ["CM1", "CM2"]),
    (re.compile(r"\bcycle ?1\b|\bmaternelle\b"), ["PS", "MS", "GS"]),
    (re.compile(r"\bcycle ?2\b"), ["CP", "CE1", "CE2"]),
    (re.compile(r"\bcycle ?3\b"), ["CM1", "CM2"]),
]
_SECONDAIRE = re.compile(r"\b(college|lycee|brevet|cycle ?4|terminale)\b|- ?[3-6]e(me)? ?-")

MATIERES: dict[str, list[str]] = {
    "Français": ["lecture", "lire", "fluence", "grammaire", "conjugaison", "orthographe", "vocabulaire", "dictee",
                 "litterature", "album", "production d'ecrit", "ecriture", "ecrire", "phonologie", "syllabe",
                 "poesie", "copie", "homophone", "phrase", "lexique", "comprehension", "langage", "francais",
                 "etude de la langue", "rallye"],
    "Mathématiques": ["math", "numeration", "calcul", "probleme", "geometrie", "mesure", "fraction", "decima",
                      "nombre", "addition", "soustraction", "multiplication", "division", "tables", "monnaie",
                      "aire", "perimetre", "proportionnalite", "automatisme", "denombr"],
    "Sciences": ["science", "vivant", "matiere", "electricite", "energie", "corps humain", "animaux", "plante",
                 "experience", "technologie", "meteo", "astronomie", "ecosysteme", "questionner le monde", "qlm",
                 "ddm", "decouverte du monde", "explorer le monde", "programmation", "scratch", "robot"],
    "Histoire-géographie": ["histoire", "geographie", "prehistoire", "moyen age", "moyen-age", "revolution",
                            "guerre", "frise", "paysage", "peuplement", "antiquite", "romain", "gaule", "roi",
                            "carte de france", "planisphere", "se reperer dans le temps", "foyers de peuplement"],
    "EMC": ["emc", "citoyen", "laicite", "republique", "debat", "philo", "esprit critique", "morale civique",
            "harcelement", "regles de vie", "civique"],
    "Langues vivantes": ["anglais", "english", "allemand", "espagnol", "langue vivante", "lve", "lver", "italien"],
    "Arts": ["arts plastiques", "arts visuels", "peinture", "dessin", "oeuvre", "artiste", "histoire de l'art",
             "monet", "art du jour"],
    "Musique": ["musique", "musical", "chant", "chanson", "comptine", "ecoute musicale", "rythme"],
    "EPS": ["eps", "sport", "motricite", "jeux collectifs", "natation", "danse", "gymnastique", "athletisme"],
    "Vivre ensemble et EVAR": ["emotion", "evar", "vivre ensemble", "egalite filles", "competences psychosociales",
                               "climat de classe", "classe paisible"],
    "Rituels et gestion de classe": ["rituel", "gestion de classe", "organiser", "organisation", "rentree",
                                     "emploi du temps", "programmation", "progression", "reunion", "debutant",
                                     "materiel", "affichage", "cahier journal"],
    "Fêtes et projets": ["noel", "avent", "halloween", "paques", "carnaval", "galette", "fete des meres",
                         "fete des peres", "projet", "escape game", "defi"],
}
EXCLURE = ["recrut", "partenaire financier", "nouveaux partenaires", "immobilier", "black friday", "soldes",
           "code promo", "offre speciale"]


# --------------------------------------------------------------------------- outils texte
def norm(text: str) -> str:
    """Minuscules sans accents, apostrophes droites : base de toutes les recherches de mots-clés."""
    text = re.sub(r"[‐‑‒–—―]", "-", (text or "").replace("’", "'").replace("œ", "oe").replace("Œ", "OE"))
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", text.lower())


def clean_html(text: str | None) -> str:
    text = re.sub(r"<(script|style)\b.*?</\1>", " ", text or "", flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(html.unescape(text))
    text = re.sub(r"(L'article|The post) .{0,200}? (est apparu en premier sur|appeared first on) .*$", "", text,
                  flags=re.S)
    return re.sub(r"\s+", " ", text).strip()


def extrait(text: str, n: int = EXTRAIT) -> str:
    text = clean_html(text)
    if len(text) <= n:
        return text
    cut = text[:n].rsplit(" ", 1)[0].rstrip(",;:.-–")
    return cut + "…"


def _date(value: str | None) -> str | None:
    if not value:
        return None
    value = value.strip()
    try:
        d = parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        try:
            d = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc).date().isoformat()


# --------------------------------------------------------------------------- lecture des flux
def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _child_text(el, *names) -> str | None:
    for c in el:
        if _local(c.tag) in names and (c.text or "").strip():
            return c.text
    return None


def parse_feed(data: bytes | str) -> list[dict]:
    """Lit un flux RSS 2.0 ou Atom et renvoie [{titre, lien, date, resume, categories}]."""
    if isinstance(data, str):
        data = data.encode("utf-8")
    root = ET.fromstring(data.lstrip())
    entries = [el for el in root.iter() if _local(el.tag) in ("item", "entry")]
    out = []
    for e in entries:
        titre = clean_html(_child_text(e, "title"))
        lien = None
        for c in e:
            if _local(c.tag) == "link":
                if c.get("href") and c.get("rel", "alternate") == "alternate":
                    lien = c.get("href")
                    break
                if (c.text or "").strip():
                    lien = c.text.strip()
                    break
        lien = lien or _child_text(e, "guid")
        resume = _child_text(e, "description", "summary") or _child_text(e, "encoded", "content") or ""
        cats = [clean_html(c.text or c.get("term") or "") for c in e if _local(c.tag) == "category"]
        if titre and lien:
            out.append({"titre": titre, "lien": lien.strip(), "date": _date(_child_text(e, "pubdate", "published",
                                                                                         "updated", "date")),
                        "resume": resume, "categories": [c for c in cats if c]})
    return out


# --------------------------------------------------------------------------- classement
def niveaux_de(text: str) -> list[str]:
    t = norm(text)
    found: set[str] = set()
    for rx, nivs in _NIV_RX:
        if rx.search(t):
            found.update(nivs)
    return [n for n in NIVEAUX if n in found]


def matieres_de(text: str) -> list[str]:
    t = norm(text)
    t_hg = t.replace("histoire de l'art", " ")  # l'histoire de l'art relève des arts, pas de l'histoire

    def has(m: str, w: str) -> bool:
        return re.search(r"\b" + re.escape(norm(w)), t_hg if m == "Histoire-géographie" else t) is not None

    return [m for m, mots in MATIERES.items() if any(has(m, w) for w in mots)]


def classer(item: dict, source: dict) -> dict | None:
    """Ajoute niveaux, cycles et matières ; None si l'article est hors sujet (secondaire, publicité…)."""
    head = " ".join([item["titre"], " ".join(item.get("categories", []))])
    full = head + " " + clean_html(item.get("resume"))
    t = norm(full)
    if any(norm(w) in t for w in EXCLURE + list(source.get("exclure", []))):
        return None
    niveaux = niveaux_de(head) or niveaux_de(full)
    if not niveaux and _SECONDAIRE.search(norm(head)):
        return None  # article qui ne vise que le collège ou le lycée
    cycles = sorted({CYCLE_DE[n] for n in niveaux}) or list(source.get("cycles") or [1, 2, 3])
    matieres = matieres_de(head) or matieres_de(full) or ["Autre"]
    return {**item, "niveaux": niveaux, "cycles": cycles, "cycle_estime": not niveaux, "matieres": matieres}


# --------------------------------------------------------------------------- stockage
def load_sources(path: Path = SOURCES) -> list[dict]:
    with path.open("rb") as f:
        return [s for s in tomllib.load(f).get("source", []) if s.get("actif", True)]


def load_store(path: Path = STORE) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"maj": None, "sources": {}, "items": []}


def merge(store: dict, found: list[dict], today: str) -> int:
    """Ajoute les nouveaux articles (dédoublonnés par lien) ; renvoie le nombre d'articles nouveaux."""
    by_id = {it["id"]: it for it in store.get("items", [])}
    new = 0
    for it in found:
        iid = hashlib.sha1(it["lien"].encode()).hexdigest()[:16]
        if iid in by_id:
            old = by_id[iid]  # mise à jour du titre, du classement… mais on garde la date de découverte
            by_id[iid] = {**it, "id": iid, "trouve_le": old.get("trouve_le", today)}
        else:
            by_id[iid] = {**it, "id": iid, "trouve_le": today}
            new += 1
    limit = (date.fromisoformat(today) - timedelta(days=MAX_AGE_DAYS)).isoformat()
    items = [it for it in by_id.values() if (it.get("date") or it["trouve_le"]) >= limit]
    items.sort(key=lambda it: (it.get("date") or it["trouve_le"], it["trouve_le"]), reverse=True)
    store["items"] = items[:MAX_ITEMS]
    store["maj"] = today
    return new


def fetch(url: str, timeout: int = 20) -> bytes:
    import requests

    r = requests.get(url, headers={"User-Agent": USER_AGENT, "Accept": "application/rss+xml, application/atom+xml, "
                                   "application/xml;q=0.9, */*;q=0.5"}, timeout=timeout)
    r.raise_for_status()
    return r.content


def collect(sources: list[dict], today: str, fetcher=fetch, log=print) -> tuple[list[dict], dict]:
    """Lit tous les flux. Un site en panne n'empêche pas de lire les autres."""
    limit = (date.fromisoformat(today) - timedelta(days=MAX_AGE_DAYS)).isoformat()
    found, status = [], {}
    for s in sources:
        try:
            items = parse_feed(fetcher(s["flux"]))
        except Exception as exc:  # noqa: BLE001 — on note l'erreur et on passe au site suivant
            status[s["nom"]] = {"ok": False, "erreur": f"{type(exc).__name__}: {str(exc)[:160]}", "verifie": today}
            log(f"  ✗ {s['nom']} : {status[s['nom']]['erreur']}")
            continue
        kept = 0
        for it in items:
            if (it.get("date") or today) < limit:
                continue
            c = classer(it, s)
            if c is None:
                continue
            c.update(source=s["nom"], site=s["site"], extrait=extrait(it.get("resume", "")))
            c.pop("resume", None)
            found.append(c)
            kept += 1
        status[s["nom"]] = {"ok": True, "articles": kept, "verifie": today}
        log(f"  ✓ {s['nom']} : {kept} article(s) retenu(s) sur {len(items)}")
    return found, status


def run(today: str | None = None, save: bool = True, store_path: Path = STORE, sources_path: Path = SOURCES,
        fetcher=fetch, log=print) -> dict:
    today = today or date.today().isoformat()
    sources = load_sources(sources_path)
    log(f"Recherche de nouvelles activités sur {len(sources)} site(s)…")
    found, status = collect(sources, today, fetcher, log)
    store = load_store(store_path)
    new = merge(store, found, today)
    store["sources"] = status
    if save:
        store_path.parent.mkdir(parents=True, exist_ok=True)
        store_path.write_text(json.dumps(store, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"{new} nouvel(le)s activité(s) ; {len(store['items'])} au total.")
    return {"nouvelles": new, "total": len(store["items"]), "sources": status}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Cherche les nouvelles activités publiées par des enseignants.")
    ap.add_argument("--test", action="store_true", help="n'enregistre rien et ne régénère pas le site")
    args = ap.parse_args(argv)
    try:
        from veille.main import PARIS

        today = datetime.now(PARIS).date().isoformat()
    except Exception:  # pragma: no cover
        today = date.today().isoformat()
    res = run(today, save=not args.test)
    if not args.test:
        from veille.config import load_config

        from .site import build

        build(load_config().docs_dir, today)
        print("Site régénéré.")
    return 0 if any(s.get("ok") for s in res["sources"].values()) or not res["sources"] else 1


if __name__ == "__main__":
    sys.exit(main())
