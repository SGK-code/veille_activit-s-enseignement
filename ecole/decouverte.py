"""Découverte automatique des activités publiées par des enseignants sur leurs sites.

Chaque semaine :
1. on lit le flux RSS public des sites de contenus/sources.toml et des sites découverts automatiquement
   (la première fois, on remonte l'historique du site sur plusieurs pages de flux) ;
2. on devine le niveau (PS… CM2), le cycle et la matière de chaque article, et on écarte ce qui n'est pas
   une activité pour l'école primaire ;
3. on découvre de nouveaux sites d'enseignants en suivant les liens publiés par les sites déjà suivis, et on
   ajoute ceux qui publient régulièrement des activités pour le primaire.
Le tout est enregistré dans data/activites_web.json ; la page « Activités » du site l'affiche avec un lien vers
l'article de l'auteur (on ne copie qu'un court extrait).

Usage : python -m ecole.decouverte                       (met à jour et régénère le site)
        python -m ecole.decouverte --test                (affiche ce qui serait trouvé, sans rien enregistrer)
        python -m ecole.decouverte --sans-nouveaux-sites (ne cherche pas de nouveaux sites)
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
import time
import tomllib
import unicodedata
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urljoin, urlsplit

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "contenus" / "sources.toml"
STORE = ROOT / "data" / "activites_web.json"
USER_AGENT = "ClasseCleEnMain/1.0 (veille pedagogique ; lecture des flux RSS publics)"
MAX_AGE_DAYS = 5 * 365  # on ignore les articles de plus de 5 ans (programmes trop anciens)
MAX_ITEMS = 6000         # taille maximale du fichier
EXTRAIT = 280            # longueur maximale de l'extrait affiché
PAGES_HISTORIQUE = 15    # pages de flux lues la première fois qu'on suit un site (≈ 150 articles)
PAGES_SEMAINE = 2        # pages relues chaque semaine
MAX_CANDIDATS = 25       # nouveaux sites testés par passage
REVERIFIER_APRES = 120   # jours avant de retester un site refusé
PAUSE = 0.5              # secondes entre deux requêtes vers un même site (politesse)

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
_SECONDAIRE = re.compile(r"\b(college|lycee|brevet|cycle ?4|terminale|segpa|erea|cfg|certificat de formation|"
                         r"[3-6]eme|sixieme|cinquieme|quatrieme|troisieme|seconde pro|cap)\b|- ?[3-6]e ?-")

MATIERES: dict[str, list[str]] = {
    "Français": ["lecture", "lire", "fluence", "grammaire", "conjugaison", "orthographe", "vocabulaire", "dictee",
                 "litterature", "album", "production d'ecrit", "ecriture", "ecrire", "phonologie", "syllabe",
                 "poesie", "copie", "homophone", "phrase", "lexique", "comprehension", "langage", "francais",
                 "etude de la langue", "rallye", "roman", "conte", "fable", "theatre"],
    "Mathématiques": ["math", "numeration", "calcul", "probleme", "geometrie", "mesure", "fraction", "decima",
                      "nombre", "addition", "soustraction", "multiplication", "division", "tables", "monnaie",
                      "aire", "perimetre", "proportionnalite", "automatisme", "denombr"],
    "Sciences": ["science", "vivant", "matiere", "electricite", "energie", "corps humain", "animaux", "plante",
                 "experience", "technologie", "meteo", "astronomie", "ecosysteme", "codage", "scratch", "robot"],
    # « Découvrir le monde » : Explorer le monde (maternelle) et Questionner le monde (CP-CE2). Toute activité de
    # sciences ou d'histoire-géographie des cycles 1 et 2 y est aussi rangée (voir classer).
    "Découvrir le monde": ["decouvrir le monde", "decouverte du monde", "ddm", "questionner le monde", "qlm",
                           "explorer le monde", "se reperer dans le temps", "se reperer dans l'espace",
                           "espace et temps", "temps qui passe", "jours de la semaine", "saisons", "cinq sens",
                           "5 sens", "tour du monde", "pays du monde", "enfants du monde", "continent",
                           "monde du vivant", "monde des objets", "elevage", "plantation", "aimant",
                           "flotte ou coule", "etats de l'eau"],
    "Histoire-géographie": ["histoire", "geographie", "prehistoire", "moyen age", "moyen-age", "revolution",
                            "guerre", "frise", "paysage", "peuplement", "antiquite", "romain", "gaule", "roi",
                            "carte de france", "planisphere", "se reperer dans le temps", "foyers de peuplement"],
    "EMC": ["emc", "citoyen", "laicite", "republique", "debat", "philo", "esprit critique", "morale civique",
            "harcelement", "regles de vie", "civique"],
    "Langues vivantes": ["anglais", "english", "allemand", "espagnol", "langue vivante", "lve", "lver", "italien"],
    "Arts": ["arts plastiques", "arts visuels", "art visuel", "peinture", "dessin", "oeuvre", "artiste",
             "histoire de l'art", "histoire des arts", "art du jour", "a la maniere d", "activites artistiques",
             "culture artistique", "land art", "pop art", "collage", "aquarelle", "pastel", "modelage", "pate a modeler",
             "monet", "kandinsky", "matisse", "joan miro", "klee", "mondrian", "picasso", "van gogh", "warhol",
             "keith haring", "kusama", "calder", "klimt", "dubuffet", "hundertwasser", "vasarely", "arcimboldo",
             "niki de saint phalle", "seurat", "chagall", "magritte", "basquiat", "delaunay", "herbin"],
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
DDM = "Découvrir le monde"
EXCLURE = ["recrut", "partenaire financier", "nouveaux partenaires", "s'abonner", "abonnement", "immobilier", "black friday", "soldes",
           "code promo", "offre speciale"]
# Exclusions communes à toutes les sources, cherchées dans le TITRE seulement (texte sans accents) : articles
# protégés par mot de passe, actualités du blog, pages commerciales, concours.
EXCLURE_TITRE = re.compile(
    r"^protege\b|\bmises? a jour\b|\bjoyeux noel\b|\bbonnes? fetes\b|\bmeilleurs voeux\b|\bbonne annee\b|"
    r"\ba petit prix\b|\bcollaboration\b|\bpartenariat\b|^(bilan du |inscription au )?concours\b|\b(bilan du|inscription au) concours\b|\bpiratee?\b|\bnouvelle deco\b|"
    r"\bnouveau look\b|\benquete aupres\b|\bvotre avis\b|\bsondage\b|\bcoffret\b|\bboutique\b|\bpromotion\b|"
    r"\ben vente\b|\bprecommande\b|\bnos livres\b|\bvotre commande\b|\bcommande de classe\b")
# Activité courte, utile pour un remplacement court : rituel, jeu, énigme, défi, calcul mental, dictée flash…
# (cherché dans le titre et les catégories, texte sans accents)
COURTE = re.compile(
    r"\b(rituels?|flash|jeux?|petits? jeux|enigmes?|defis?|devinettes?|charades?|rebus|calcul mental|"
    r"calcul (rapide|labyrinthe)|labyrinthes?|problemes? du jour|mot du jour|phrase du jour|jogging d.ecriture|"
    r"dictees?( flash)?|copie cachee|quart d.heure|(5|10|15) minutes|remplacements? courts?|remplacant|"
    r"sans preparation|coloriages? magiques?|mots (croises|meles)|bataille navale|loto|memory|domino|"
    r"brain ?breaks?|chaque jour compte|ceintures?|cartes? a taches|ateliers? (autonomes?|de lecture)|"
    r"fond de classe|activites? (rapides?|courtes?)|comptines?|jeux de doigts|seance unique)\b")
# Vieil article republié : sa date de publication ne reflète pas sa nouveauté
REPUBLIE = re.compile(r"\b(fais|fait|je fais) remonter|\bremonte (un|cet) (tres )?(vieil|ancien) article|"
                      r"\barticle (initialement|deja) publie|\brepublication\b|\bvieil article\b")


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
    text = re.sub(r"(L['’]article|The post) .{0,200}? (est apparu en premier sur|appeared first on) .*$", "", text,
                  flags=re.S)
    return re.sub(r"\s+", " ", text).strip()


# Restes de WordPress et textes de boutons collés aux extraits
_BOUTONS = re.compile(r"\s*\b(Télécharger les documents|Télécharger le document|Lire la suite|Lire plus|"
                      r"En savoir plus|Continuer la lecture|Continue reading|Read more)\b\s*", re.I)
_PIED_WP = re.compile(r"\s*(?:\bPlus\s+)?\b(L['’]article|Cet article|The post)\b.{0,240}?(est apparu|appeared first).*$",
                      re.S)
# « Plus » (bouton « lire la suite ») suivi du pied de page WordPress coupé, ou boutons de téléchargement Pass Education
_FIN_PARASITE = re.compile(r"\s*(\bPlus\s+(L['’]article|Cet article)\b|\bVoir les fiches).*$", re.S)


def nettoyer_titre(titre: str) -> str:
    """Espaces en trop et espace avant une virgule ou un point (« … bois » , une chanson » → « … bois », une chanson »)."""
    return re.sub(r"\s+([,.)])", r"\1", re.sub(r"\s+", " ", titre or "")).strip()


def nettoyer_extrait(text: str, titre: str | None = None) -> str:
    """Retire les mentions automatiques des blogs (« L'article … est apparu en premier sur … », « [...] »,
    « Lire la suite », « Plus ») et corrige la ponctuation. Avec le titre de l'article, retire aussi cette mention
    quand elle a été coupée par la longueur maximale de l'extrait."""
    text = re.sub(r"\s+", " ", text or "").strip()
    tronque = text.endswith("…")
    text = _PIED_WP.sub("", text).strip()
    text = _FIN_PARASITE.sub("", text).strip()
    if tronque:  # pied de page coupé par la longueur maximale : « … Cet article Exercices en… »
        text = re.sub(r"(?<=\S)\s+(L['’]article|Cet article)(\s+\S+){0,5}…$", "", text).strip()
    if titre:
        debut = re.escape(re.sub(r"\s+", " ", titre).strip()[:25])
        text = re.sub(r"\s*(?:\bPlus\s+)?\b(L['’]article|Cet article|The post) " + debut + r".*$", "", text, flags=re.S).strip()
    text = _BOUTONS.sub(" ", text)
    text = re.sub(r"\s*\[(\.\.\.|…)\]\s*", "… ", text)
    text = re.sub(r"\s+([,.;:!?)])", lambda m: m.group(1) if m.group(1) in ",.)" else " " + m.group(1), text)
    text = re.sub(r"\s*\bPlus$", "", text).strip()
    text = re.sub(r"(…\s*)+$", "…", text).strip()
    if tronque and text and not text.endswith(("…", ".", "!", "?", "»")):
        text = text.rstrip(",;:.-–") + "…"
    if re.search(r"pas d['’]extrait,? car cette publication est prot[ée]g[ée]e", text, re.I):
        return ""
    return text


def extrait(text: str, n: int = EXTRAIT, titre: str | None = None) -> str:
    text = clean_html(text)
    if len(text) > n:
        text = text[:n].rsplit(" ", 1)[0].rstrip(",;:.-–") + "…"
    return nettoyer_extrait(text, titre)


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


_XML_INTERDIT = re.compile(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def parse_feed(data: bytes | str) -> list[dict]:
    """Lit un flux RSS 2.0 ou Atom et renvoie [{titre, lien, date, resume, categories}]."""
    if isinstance(data, str):
        data = data.encode("utf-8")
    root = ET.fromstring(_XML_INTERDIT.sub(b"", data.lstrip()))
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
        desc = _child_text(e, "description", "summary") or ""
        content = _child_text(e, "encoded", "content") or ""
        cats = [clean_html(c.text or c.get("term") or "") for c in e if _local(c.tag) == "category"]
        if titre and lien:
            out.append({"titre": titre, "lien": lien.strip(), "date": _date(_child_text(e, "pubdate", "published",
                                                                                         "updated", "date")),
                        "resume": desc or content, "categories": [c for c in cats if c],
                        "liens": liens_de(desc + " " + content)})
    return out


# --------------------------------------------------------------------------- Edumoov (pas de flux RSS)
# Edumoov publie les fiches de préparation que les enseignants partagent, sur des pages de liste par cycle
# (9 séquences par page, les plus récentes d'abord). On lit ces pages comme un flux.
_EDU_CARTE = re.compile(r'<a href="(/documents_sequences/view/\d+)"[^>]*class="sequence-card(.*?)</a>', re.S)


def parse_edumoov(page_html: str, base: str = "https://www.edumoov.com") -> list[dict]:
    """Séquences d'une page de liste Edumoov, au même format que parse_feed."""
    out = []
    for lien, carte in _EDU_CARTE.findall(page_html):
        def champ(rx: str) -> str:
            m = re.search(rx, carte, re.S)
            return clean_html(m.group(1)) if m else ""

        titre = champ(r"<h6>(.*?)</h6>")
        if not titre:
            continue
        niveaux = champ(r'class="sequence-grades">\s*<strong>(.*?)</strong>')
        matieres = list(dict.fromkeys(re.findall(r'class="subject-icon" title="([^"]+)"', carte)))
        nb = champ(r'class="sequence-card-num"><strong>(\d+) s')
        desc = champ(r'class="sequence-card-description">(.*?)</div>')
        auteur = re.search(r"<strong>([^<]+)</strong> le (\d\d)/(\d\d)/(\d{4})", carte)
        cats = [c for c in [niveaux, *matieres] if c]
        if nb == "1":
            cats.append("séance unique")
        resume = " ".join(x for x in [
            desc, f"Séquence de {nb} séance{'s' if nb not in ('', '1') else ''}" if nb else "",
            f"partagée par {clean_html(auteur.group(1))}." if auteur else ""] if x)
        out.append({"titre": titre, "lien": urljoin(base, lien),
                    "date": f"{auteur.group(4)}-{auteur.group(3)}-{auteur.group(2)}" if auteur else None,
                    "resume": resume, "categories": cats, "liens": []})
    return out


def feed_title(data: bytes | str) -> str | None:
    """Titre du site d'après son flux (balise title du channel RSS ou du feed Atom)."""
    if isinstance(data, str):
        data = data.encode("utf-8")
    root = ET.fromstring(_XML_INTERDIT.sub(b"", data.lstrip()))
    chan = next((el for el in root.iter() if _local(el.tag) == "channel"), root)
    return clean_html(_child_text(chan, "title")) or None


_HREF = re.compile(r"""href\s*=\s*["']([^"'#]+)["']""", re.I)


def liens_de(html_text: str) -> list[str]:
    return [u for u in _HREF.findall(html.unescape(html_text or "")) if u.startswith("http")]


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
    if EXCLURE_TITRE.search(norm(item["titre"])):
        return None
    # le niveau écrit dans le titre prime sur les catégories du blog (« Cycle 3 » rangé à côté de « CE2 »)
    niveaux = niveaux_de(item["titre"]) or niveaux_de(head) or niveaux_de(full)
    if not niveaux and _SECONDAIRE.search(norm(head)):
        return None  # article qui ne vise que le collège ou le lycée
    # sans niveau dans l'article : on ne devine le cycle que si le site ne s'adresse qu'à un seul cycle
    src_cycles = list(source.get("cycles") or [])
    cycles = sorted({CYCLE_DE[n] for n in niveaux}) or (src_cycles if len(src_cycles) == 1 else [])
    matieres = matieres_de(head) or matieres_de(full) or ["Autre"]
    # Edumoov : l'auteur choisit lui-même le domaine de sa fiche, plus sûr que les mots du titre
    if source.get("type") == "edumoov":
        matieres = matieres_de(" ".join(item.get("categories", []))) or matieres
    # article lu dans une rubrique thématique du blog (« Arts visuels »…) : sa matière est connue
    if item.get("matiere_flux") and item["matiere_flux"] not in matieres:
        matieres = [m for m in matieres if m != "Autre"] + [item["matiere_flux"]]
    # en cycles 1 et 2, les sciences et l'histoire-géographie relèvent de « Découvrir le monde »
    if (cycles and set(cycles) <= {1, 2} and DDM not in matieres
            and {"Sciences", "Histoire-géographie"} & set(matieres)):
        matieres = matieres + [DDM]
    out = {**item, "niveaux": niveaux, "cycles": cycles, "cycle_estime": not niveaux, "matieres": matieres}
    if COURTE.search(norm(head)):
        out["courte"] = True
    else:
        out.pop("courte", None)
    if REPUBLIE.search(t):
        out["republie"] = True
    else:
        out.pop("republie", None)
    return out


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
            it = dict(it)
            # article déjà lu dans une rubrique thématique (« Arts visuels ») puis relu dans le flux principal :
            # on garde la matière de la rubrique
            m = old.get("matiere_flux")
            if m and not it.get("matiere_flux"):
                it["matiere_flux"] = m
                if m not in it.get("matieres", []):
                    it["matieres"] = [x for x in it.get("matieres", []) if x != "Autre"] + [m]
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
                                   "application/xml;q=0.9, text/html;q=0.8, */*;q=0.5"}, timeout=timeout)
    r.raise_for_status()
    return r.content


def _page_url(flux: str, n: int, type_: str | None = None) -> str:
    """Page n d'un flux (WordPress : ?paged=n ; les autres moteurs ignorent le paramètre ; Edumoov : /page:n)."""
    if n == 1:
        return flux
    if type_ == "edumoov":
        return f"{flux.rstrip('/')}/page:{n}"
    return f"{flux}{'&' if '?' in flux else '?'}paged={n}"


def lire_source(s: dict, pages: int, fetcher=fetch, sleep=time.sleep) -> list[dict]:
    """Lit jusqu'à `pages` pages du flux d'un site ; s'arrête dès qu'une page n'apporte rien de nouveau."""
    items, seen = [], set()
    type_ = s.get("type")

    def lire(url: str) -> list[dict]:
        data = fetcher(url)
        return parse_edumoov(data.decode("utf-8", "ignore")) if type_ == "edumoov" else parse_feed(data)

    for n in range(1, pages + 1):
        try:
            page = lire(_page_url(s["flux"], n, type_))
        except Exception:
            if n > 1:
                break
            sleep(PAUSE)
            page = lire(_page_url(s["flux"], n, type_))  # second essai, sinon l'erreur remonte
        new = [i for i in page if i["lien"] not in seen]
        if not new:
            break
        items += new
        seen.update(i["lien"] for i in new)
        if n < pages:
            sleep(PAUSE)
    return items


def _flux_de(s: dict) -> list[tuple[str, str | None, str]]:
    """Flux à lire pour un site : (adresse, matière imposée, clé d'historique). Le flux principal d'abord, puis
    les flux thématiques (`flux_extra`, par exemple la rubrique « Arts visuels » du blog) : ils remontent les
    anciennes activités d'une matière que le flux principal, limité aux derniers articles, ne montre plus."""
    out = [(s["flux"], None, s["nom"])]
    for e in s.get("flux_extra", []):
        e = {"flux": e} if isinstance(e, str) else e
        out.append((e["flux"], e.get("matiere"), f"{s['nom']} | {e['flux']}"))
    return out


def collect(sources: list[dict], today: str, fetcher=fetch, log=print, historique: dict | None = None,
            sleep=time.sleep) -> tuple[list[dict], dict, list[str]]:
    """Lit tous les flux. Un site en panne n'empêche pas de lire les autres.
    Renvoie (activités classées, état de chaque site, liens trouvés dans les articles)."""
    historique = historique if historique is not None else {}
    limit = (date.fromisoformat(today) - timedelta(days=MAX_AGE_DAYS)).isoformat()
    found, status, links = [], {}, []
    for s in sources:
        kept, lus, premier = 0, 0, False
        for n, (flux, matiere, cle) in enumerate(_flux_de(s)):
            first = cle not in historique
            try:
                pages = s.get("pages_historique", PAGES_HISTORIQUE) if first else s.get("pages_semaine", PAGES_SEMAINE)
                items = lire_source({**s, "flux": flux}, pages, fetcher, sleep)
            except Exception as exc:  # noqa: BLE001 — on note l'erreur et on passe au site suivant
                if n == 0:
                    status[s["nom"]] = {"ok": False, "erreur": f"{type(exc).__name__}: {str(exc)[:160]}",
                                        "verifie": today}
                    log(f"  x {s['nom']} : {status[s['nom']]['erreur']}")
                    break
                log(f"  x {s['nom']} (flux {flux}) : {type(exc).__name__}")  # flux thématique : on continue
                continue
            historique.setdefault(cle, today)
            premier = premier or first
            lus += len(items)
            for it in items:
                links += it.get("liens", [])
                if (it.get("date") or today) < limit:
                    continue
                if matiere:
                    it["matiere_flux"] = matiere
                c = classer(it, s)
                if c is None:
                    continue
                c.update(source=s["nom"], site=s["site"], extrait=extrait(it.get("resume", ""), titre=it["titre"]))
                for k in ("resume", "liens"):
                    c.pop(k, None)
                found.append(c)
                kept += 1
        else:
            status[s["nom"]] = {"ok": True, "articles": kept, "verifie": today}
            log(f"  ok {s['nom']} : {kept} activité(s) retenue(s) sur {lus} article(s)"
                f"{' (historique)' if premier else ''}")
    return found, status, links


# --------------------------------------------------------------------------- découverte de nouveaux sites
BLOQUES = ("facebook.", "fb.me", "instagram.", "pinterest.", "youtube.", "youtu.be", "twitter.", "x.com", "tiktok.",
           "linkedin.", "google.", "goo.gl", "amazon.", "amzn.", "fnac.", "cultura.", "decitre.", "leslibraires.",
           "wikipedia.", "wikimedia.", "wordpress.com", "wordpress.org", "gravatar.", "wp.me", "canva.", "dropbox.",
           "padlet.", "genial.ly", "learningapps.", "apple.", "microsoft.", "gouv.fr", "legifrance.", "etsy.",
           "teacherspayteachers.", "paypal.", "tipeee.", "ko-fi.", "buymeacoffee.", "bit.ly", "t.co", "feedburner.",
           "w3.org", "schema.org", "creativecommons.", "jetpack.", "akismet.", "mailchimp.", "brevo.", "sendinblue.",
           "calameo.", "issuu.", "archive.org", "spotify.", "deezer.", "whatsapp.", "telegram.", "snapchat.",
           "vimeo.", "dailymotion.", "twitch.", "cloudflare.", "gstatic.", "doubleclick.", "bing.", "yahoo.",
           "qwant.", "lemonde.", "lefigaro.", "francetvinfo.", "ouest-france.", "20minutes.", "leparisien.",
           # boutiques en ligne : pas des activités partagées par des enseignants
           "boutique.", "shop.", "store.", "magasin.", "-shop.", "-boutique.",
           # réseaux de diffusion (CDN) : copies d'un site déjà suivi, pas un nouveau site
           "rocketcdn.", "cdn.", "cloudfront.", "akamai", "fastly.", "b-cdn.", "wp.com")
TEACHER_WORDS = ("classe", "eleve", "maternelle", "cycle", "sequence", "seance", "fiche", "lecon", "maitresse",
                 "maitre", "ecole", "rituel", "exercice", "evaluation", "atelier", "album", "lecture", "calcul",
                 "grammaire", "conjugaison", "orthographe", "numeration", "geometrie", "rentree", "programmation",
                 "eps", "emc", "histoire", "geographie", "sciences", "poesie", "dictee", "jeu", "projet", "cahier")
_FR = re.compile(r"\b(le|la|les|des|du|de|et|en|un|une|pour|au|aux|sur)\b")
_ALTERNATE = re.compile(r"<link\b[^>]*>", re.I)


def domaine(url: str) -> str:
    host = urlsplit(url).netloc.lower().split("@")[-1].split(":")[0]
    return host[4:] if host.startswith("www.") else host


def _bloque(host: str) -> bool:
    return not host or "." not in host or any(b in host for b in BLOQUES)


def flux_annonces(page_html: str, base: str) -> list[str]:
    """Flux RSS/Atom déclarés dans l'en-tête d'une page (<link rel="alternate" type="application/rss+xml">)."""
    out = []
    for tag_ in _ALTERNATE.findall(page_html):
        low = tag_.lower()
        if "alternate" in low and ("rss+xml" in low or "atom+xml" in low):
            m = re.search(r"""href\s*=\s*["']([^"']+)["']""", tag_, re.I)
            if m and "comment" not in m.group(1).lower():
                out.append(urljoin(base, html.unescape(m.group(1))))
    return out


def evaluer(items: list[dict], today: str) -> tuple[bool, str, list[int]]:
    """Le flux est-il celui d'un site d'enseignant du premier degré, en français et actif ?"""
    if len(items) < 3:
        return False, "moins de 3 articles", []
    dates = sorted(i["date"] for i in items if i.get("date"))
    if not dates or dates[-1] < (date.fromisoformat(today) - timedelta(days=365)).isoformat():
        return False, "pas d'article depuis un an", []
    heads = [norm(i["titre"] + " " + " ".join(i.get("categories", []))) for i in items]
    nivs = [niveaux_de(h) for h in heads]
    prof = sum(1 for h, n in zip(heads, nivs) if n or any(re.search(r"\b" + w, h) for w in TEACHER_WORDS))
    fr = sum(1 for i in items if _FR.search(norm(i["titre"])))
    sec = sum(1 for h, n in zip(heads, nivs) if not n and _SECONDAIRE.search(h))
    if fr < len(items) / 2:
        return False, "site non francophone", []
    if sec > len(items) * 0.3:
        return False, "site surtout pour le secondaire", []
    if prof < len(items) / 2:
        return False, "peu d'articles pédagogiques pour l'école", []
    cycles = sorted({CYCLE_DE[n] for ns in nivs for n in ns}) or [1, 2, 3]
    return True, "site d'enseignant du primaire", cycles


def tester_site(site: str, fetcher=fetch) -> tuple[dict | None, str]:
    """Cherche le flux d'un site (annoncé dans la page d'accueil, sinon adresses habituelles) et le lit."""
    candidates = []
    try:
        candidates += flux_annonces(fetcher(site).decode("utf-8", "ignore"), site)
    except Exception:  # noqa: BLE001
        pass
    root = site.rstrip("/")
    candidates += [root + "/feed/", root + "/feeds/posts/default", root + "/rss"]
    for flux in dict.fromkeys(candidates):
        try:
            data = fetcher(flux)
            items = parse_feed(data)
        except Exception:  # noqa: BLE001
            continue
        if items:
            return {"flux": flux, "data": data, "items": items}, ""
    return None, "aucun flux RSS trouvé"


def decouvrir(store: dict, sources: list[dict], links: list[str], today: str, exclus: set[str], fetcher=fetch,
              log=print, sleep=time.sleep) -> list[dict]:
    """Teste les sites cités par les sites suivis et ajoute ceux qui publient des activités pour le primaire."""
    connus = {domaine(s["site"]) for s in sources} | {domaine(s["flux"]) for s in sources}
    rejetes = store.setdefault("rejetes", {})
    limit = (date.fromisoformat(today) - timedelta(days=REVERIFIER_APRES)).isoformat()
    links = list(links)
    # les pages d'accueil des sites suivis contiennent souvent une liste de blogs amis
    for s in sources:
        try:
            links += liens_de(fetcher(s["site"]).decode("utf-8", "ignore"))
        except Exception:  # noqa: BLE001
            pass
    counts: dict[str, int] = {}
    for u in links:
        h = domaine(u)
        if _bloque(h) or h in connus or h in exclus or (h in rejetes and rejetes[h]["le"] >= limit):
            continue
        counts[h] = counts.get(h, 0) + 1
    ajoutes = []
    for h, _n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:MAX_CANDIDATS]:
        site = f"https://{h}/"
        found, raison = tester_site(site, fetcher)
        sleep(PAUSE)
        if found:
            ok, raison, cycles = evaluer(found["items"], today)
            if ok:
                try:
                    nom = feed_title(found["data"]) or h
                except ET.ParseError:
                    nom = h
                # même nom qu'un site déjà suivi (à l'accent près) : c'est une copie de ce site, pas un nouveau
                if any(norm(nom) == norm(s["nom"]) for s in sources + ajoutes):
                    rejetes[h] = {"le": today, "raison": "copie d'un site déjà suivi"}
                    continue
                ajoutes.append({"nom": nom, "site": site, "flux": found["flux"], "cycles": cycles, "ajoute_le": today})
                connus.add(h)
                rejetes.pop(h, None)
                log(f"  + nouveau site trouvé : {nom} ({site})")
                continue
        rejetes[h] = {"le": today, "raison": raison}
    store.setdefault("sites_auto", []).extend(ajoutes)
    return ajoutes


# --------------------------------------------------------------------------- recherche en direct
# La page « Activités » peut interroger en direct le moteur de recherche des sites WordPress suivis, depuis le
# navigateur de l'enseignant. Chaque semaine, on note les sites qui l'acceptent (réponse JSON et en-tête CORS).
ORIGINE_SITE = "https://sgk-code.github.io"


def api_ouverte(site: str, timeout: int = 15) -> bool:
    """Le site répond-il à la recherche WordPress depuis une autre page web (CORS) ?"""
    import requests

    def chercher(mot: str):
        return requests.get(site.rstrip("/") + "/wp-json/wp/v2/posts",
                            params={"search": mot, "per_page": 1, "_fields": "link"},
                            headers={"User-Agent": USER_AGENT, "Origin": ORIGINE_SITE}, timeout=timeout)

    try:
        r = chercher("classe")
        acao = r.headers.get("Access-Control-Allow-Origin", "")
        if not (r.ok and r.headers.get("Content-Type", "").startswith("application/json")
                and acao in ("*", ORIGINE_SITE) and isinstance(r.json(), list)):
            return False
        # un moteur qui renvoie des articles pour un mot qui n'existe pas ignore la demande : inutilisable
        r2 = chercher("zqxjvwk")
        return r2.ok and r2.json() == []
    except Exception:  # noqa: BLE001
        return False


def sites_recherche(sources: list[dict], status: dict, tester=api_ouverte, sleep=time.sleep) -> list[dict]:
    """Sites suivis qui acceptent la recherche en direct (lus avec succès cette semaine)."""
    out = []
    for s in sources:
        if status.get(s["nom"], {}).get("ok") and tester(s["site"]):
            out.append({"nom": s["nom"], "site": s["site"]})
        sleep(0.1)
    return sorted(out, key=lambda x: x["nom"].lower())


# --------------------------------------------------------------------------- passage complet
def load_exclusions(path: Path = SOURCES) -> set[str]:
    with path.open("rb") as f:
        return {domaine(u) if "/" in u else u.lower().removeprefix("www.")
                for u in tomllib.load(f).get("exclure_sites", [])}


def run(today: str | None = None, save: bool = True, store_path: Path = STORE, sources_path: Path = SOURCES,
        fetcher=fetch, log=print, sleep=time.sleep, chercher_sites: bool = True, tester_api=None) -> dict:
    today = today or date.today().isoformat()
    store = load_store(store_path)
    exclus = load_exclusions(sources_path)
    seeds = load_sources(sources_path)
    seed_hosts = {domaine(s["site"]) for s in seeds}
    auto = [s for s in store.get("sites_auto", []) if domaine(s["site"]) not in exclus
            and domaine(s["site"]) not in seed_hosts and not _bloque(domaine(s["site"]))]
    store["sites_auto"] = auto
    sources = seeds + auto
    historique = store.setdefault("historique", {})
    log(f"Recherche de nouvelles activités sur {len(sources)} site(s)…")
    found, status, links = collect(sources, today, fetcher, log, historique, sleep)
    if chercher_sites:
        log("Recherche de nouveaux sites d'enseignants…")
        ajoutes = decouvrir(store, sources, links, today, exclus, fetcher, log, sleep)
        if ajoutes:
            more, st2, _ = collect(ajoutes, today, fetcher, log, historique, sleep)
            found += more
            status.update(st2)
    # on retire les activités des sites exclus entre-temps, et on reclasse les anciennes activités avec les
    # règles actuelles (titre, catégories, extrait), pour que tout le site suive le même classement
    by_name = {s["nom"]: s for s in seeds + store.get("sites_auto", [])}
    kept = []
    for it in store.get("items", []):
        src = by_name.get(it.get("source"))
        if src is None:
            continue
        c = classer({**it, "resume": it.get("extrait", "")}, src)
        if c is not None:
            c.pop("resume", None)
            c["extrait"] = nettoyer_extrait(c.get("extrait", ""), c["titre"])
            kept.append(c)
    store["items"] = kept
    new = merge(store, found, today)
    store["sources"] = status
    # sites interrogeables en direct depuis la page « Activités » (test réel seulement avec le vrai réseau)
    tester_api = tester_api or (api_ouverte if fetcher is fetch else None)
    if tester_api is not None:
        log("Test de la recherche en direct sur les sites suivis…")
        store["recherche_directe"] = sites_recherche(seeds + store.get("sites_auto", []), status, tester_api, sleep)
        log(f"  {len(store['recherche_directe'])} site(s) interrogeable(s) en direct.")
    if save:
        store_path.parent.mkdir(parents=True, exist_ok=True)
        store_path.write_text(json.dumps(store, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"{new} nouvelle(s) activité(s) ; {len(store['items'])} au total ; "
        f"{len(store.get('sites_auto', []))} site(s) découvert(s) automatiquement.")
    return {"nouvelles": new, "total": len(store["items"]), "sources": status,
            "sites_auto": len(store.get("sites_auto", []))}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Cherche les nouvelles activités publiées par des enseignants.")
    ap.add_argument("--test", action="store_true", help="n'enregistre rien et ne régénère pas le site")
    ap.add_argument("--sans-nouveaux-sites", action="store_true", help="ne cherche pas de nouveaux sites")
    args = ap.parse_args(argv)
    from .site import build, paris_today

    today = paris_today()
    print(f"=== Mise à jour du {today} ===")
    res = run(today, save=not args.test, chercher_sites=not args.sans_nouveaux_sites)
    if not args.test:
        build(today=today)
        print("Site régénéré.")
    return 0 if any(s.get("ok") for s in res["sources"].values()) or not res["sources"] else 1


if __name__ == "__main__":
    sys.exit(main())
