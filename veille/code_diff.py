"""Détection des articles du Code du travail créés / modifiés / abrogés.

Principe : chaque version d'article a un identifiant LEGIARTI unique et figé.
On photographie chaque jour la table des matières (numéro d'article -> id de la version
en vigueur). Si l'id d'un numéro change, l'article a été modifié ; un numéro nouveau =
création ; un numéro disparu = abrogation (ou renumérotation).
"""
from __future__ import annotations

from .textutil import lf_date, strip_html

# États Légifrance d'une version qui n'est plus (ou jamais) applicable
DEAD_STATES = {"ABROGE", "ANNULE", "PERIME", "DISJOINT", "TRANSFERE", "MODIFIE_MORT_NE"}
# Préférence quand plusieurs versions d'un même numéro apparaissent et que les dates manquent
RANK = {"VIGUEUR": 0, "VIGUEUR_ETEN": 0, "VIGUEUR_NON_ETEN": 0, "VIGUEUR_DIFF": 1}


def _valid_at(node: dict, at: str | None) -> bool | None:
    """True/False si les dates de la version permettent de trancher, None sinon."""
    start, end = lf_date(node.get("dateDebut")), lf_date(node.get("dateFin"))
    if not at or (start is None and end is None):
        return None
    if start and start > at:
        return False
    if end and end <= at:
        return False
    return True


def extract_articles(toc, at_date: str | None = None) -> dict[str, dict]:
    """Parcourt récursivement la réponse /consult/code/tableMatieres (format tolérant).

    Si les nœuds portent des dates, on garde la version applicable à `at_date` ;
    sinon on se fie à l'état (une version « MODIFIE » ou « ABROGE_DIFF » peut être
    la version actuelle d'un article qui changera plus tard : on la garde).
    """
    found: dict[str, dict] = {}

    def walk(node, path: list[str]):
        if isinstance(node, list):
            for child in node:
                walk(child, path)
            return
        if not isinstance(node, dict):
            return
        node_id = str(node.get("id") or "")
        title = node.get("title") or node.get("titre")
        if node_id.startswith("LEGIARTI") and node.get("num"):
            etat = node.get("etat")
            valid = _valid_at(node, at_date)
            if valid is False or (valid is None and etat in DEAD_STATES):
                return
            rank = 0 if valid else RANK.get(etat, 2)
            num = str(node["num"]).strip()
            prev = found.get(num)
            if prev is None or rank < prev["_rank"]:
                found[num] = {"id": node_id, "etat": etat, "path": " > ".join(path[-3:]), "_rank": rank}
            return
        child_path = path + [title] if (title and node_id.startswith("LEGISCTA")) else path
        for value in node.values():
            if isinstance(value, (list, dict)):
                walk(value, child_path)

    walk(toc, [])
    for v in found.values():
        v.pop("_rank", None)
    return found


def fetch_article(piste, db, article_id: str | None) -> dict | None:
    """Récupère une version d'article (avec cache : une version LEGIARTI ne change jamais)."""
    if not article_id:
        return None
    cached = db.get_article(article_id)
    if cached:
        return cached
    art = parse_article(piste.get_article(article_id))
    art["id"] = art.get("id") or article_id
    db.put_article(art)
    return art


def diff_snapshots(old: dict[str, dict], new: dict[str, dict]) -> list[dict]:
    changes = []
    for num, cur in new.items():
        prev = old.get(num)
        if prev is None:
            changes.append({"kind": "créé", "num": num, "old_id": None, "new_id": cur["id"], "path": cur.get("path")})
        elif prev["id"] != cur["id"]:
            changes.append({"kind": "modifié", "num": num, "old_id": prev["id"], "new_id": cur["id"], "path": cur.get("path")})
    for num, prev in old.items():
        if num not in new:
            changes.append({"kind": "abrogé", "num": num, "old_id": prev["id"], "new_id": None, "path": prev.get("path")})
    order = {"modifié": 0, "créé": 1, "abrogé": 2}
    return sorted(changes, key=lambda c: (order[c["kind"]], _num_key(c["num"])))


def _num_key(num: str):
    import re

    parts = re.findall(r"\d+|\D+", num)
    return [int(p) if p.isdigit() else p for p in parts]


def parse_article(resp: dict) -> dict:
    """Normalise la réponse /consult/getArticle."""
    a = resp.get("article", resp) if isinstance(resp, dict) else {}
    texte = a.get("texte") or strip_html(a.get("texteHtml"))
    if a.get("texteHtml") and len(strip_html(a.get("texteHtml"))) > len(texte or ""):
        texte = strip_html(a["texteHtml"])
    versions = [
        {"id": v["id"], "date_debut": lf_date(v.get("dateDebut")), "date_fin": lf_date(v.get("dateFin")),
         "etat": v.get("etat")}
        for v in (a.get("articleVersions") or [])
        if isinstance(v, dict) and str(v.get("id") or "").startswith("LEGIARTI")
    ]
    return {
        "versions": versions,
        "id": a.get("id"),
        "num": a.get("num"),
        "texte": (texte or "").strip(),
        "date_debut": lf_date(a.get("dateDebut")),
        "date_fin": lf_date(a.get("dateFin")),
        "etat": a.get("etat"),
        "source": _modifying_text(a),
        "source_fin": _modifying_text(a, target_date=lf_date(a.get("dateFin")) or "", prefer_types=("ABROG",))
        if lf_date(a.get("dateFin")) else None,
    }


def _modifying_text(a: dict, target_date: str | None = None, prefer_types: tuple = ()) -> str | None:
    """Essaie de retrouver le texte (loi, décret…) à l'origine de cette version
    (ou, pour une abrogation, le texte qui y met fin)."""
    links = [l for l in (a.get("lienModifications") or []) if isinstance(l, dict) and l.get("textTitle")]
    if target_date is None:
        target_date = lf_date(a.get("dateDebut"))
    for link in links:
        if prefer_types and any(t in str(link.get("linkType") or "").upper() for t in prefer_types):
            return link["textTitle"]
    best, best_date = None, ""
    for link in links:
        d_eff = lf_date(link.get("dateDebutCible") or link.get("dateDebut"))
        d_pub = lf_date(link.get("datePubliTexte") or link.get("date")) or ""
        # on privilégie le lien dont la date d'effet colle à la date visée, sinon le plus récent
        if target_date and (d_eff == target_date or d_pub == target_date):
            return link["textTitle"]
        if d_pub >= best_date:
            best, best_date = link["textTitle"], d_pub
    return best
