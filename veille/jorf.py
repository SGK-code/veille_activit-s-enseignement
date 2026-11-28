"""Repérage des nouveaux textes publiés au Journal officiel qui citent le Code du travail."""
from __future__ import annotations

import re

from .textutil import lf_date, strip_html, truncate

# clés dont on récupère le contenu, dans cet ordre (la "notice" résume souvent le texte)
_CONTENT_KEYS = ("notice", "visa", "content", "texte", "texteHtml", "nota")


def extract_search_results(resp: dict) -> list[dict]:
    items = []
    for r in (resp or {}).get("results", []) or []:
        titles = r.get("titles") or []
        for t in titles:
            cid = t.get("cid") or t.get("id")
            if not cid or not str(cid).startswith("JORFTEXT"):
                continue
            items.append(
                {
                    "cid": cid,
                    "title": strip_html(t.get("title") or r.get("title") or ""),
                    "nature": r.get("nature"),
                    "date": lf_date(r.get("datePublication") or r.get("date") or r.get("dateTexte")),
                }
            )
    return items


def total_results(resp: dict) -> int:
    return int((resp or {}).get("totalResultNumber") or 0)


def is_excluded(title: str, patterns: list[str]) -> bool:
    low = title.lower()
    return any(p.lower() in low for p in patterns)


def find_new_texts(piste, db, start: str, end: str, phrases: list[str], exclude: list[str], page_size: int = 100):
    seen: dict[str, dict] = {}
    for phrase in phrases:
        page = 1
        while True:
            resp = piste.search_jorf(phrase, start, end, page=page, page_size=page_size)
            batch = extract_search_results(resp)
            for item in batch:
                seen.setdefault(item["cid"], item)
            if not batch or page * page_size >= total_results(resp) or page >= 20:
                break
            page += 1
    out = [i for i in seen.values() if not db.jorf_seen(i["cid"])]
    return sorted(out, key=lambda i: (i.get("date") or "", i["title"]), reverse=True)


def text_content(resp: dict, limit: int = 20000) -> tuple[str, dict]:
    """Concatène notice + articles d'un texte JORF en texte brut."""
    chunks: list[str] = []

    def walk(node):
        if isinstance(node, list):
            for c in node:
                walk(c)
        elif isinstance(node, dict):
            num = node.get("num")
            for key in _CONTENT_KEYS:
                val = node.get(key)
                if isinstance(val, str) and val.strip():
                    clean = strip_html(val)
                    if clean:
                        chunks.append((f"Article {num} : " if num and key in ("content", "texte", "texteHtml") else "") + clean)
            for k, v in node.items():
                if k not in _CONTENT_KEYS and isinstance(v, (list, dict)):
                    walk(v)

    walk(resp)
    meta = {
        "title": strip_html((resp or {}).get("title") or ""),
        "nor": (resp or {}).get("nor"),
        "date": lf_date((resp or {}).get("dateTexte") or (resp or {}).get("datePubli")),
    }
    # dédoublonnage en gardant l'ordre
    uniq, seen = [], set()
    for c in chunks:
        if c not in seen:
            uniq.append(c)
            seen.add(c)
    # Les annexes arrivent souvent avant les articles dans la réponse de l'API : on remet les articles
    # en premier pour qu'ils ne soient pas coupés par la limite de taille envoyée à l'IA.
    head, arts, annexes, in_annex = [], [], [], False
    for c in uniq:
        if re.match(r"Article \S+ : ", c):
            arts.append(c)
            in_annex = False
        elif re.match(r"ANNEXES?\b", c) or in_annex:
            annexes.append(c)
            in_annex = True
        else:
            (arts if arts else head).append(c)
    ordered = head + arts + (["--- ANNEXES ---"] + annexes if annexes else [])
    return truncate("\n\n".join(ordered), limit), meta
