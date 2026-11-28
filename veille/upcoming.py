"""Changements à venir : articles déjà modifiés au JO mais dont l'application est différée.

Principe : on compare la table des matières à la date du passage avec celle à une date future
(par défaut dans 3 ans). Tout numéro dont la version diffère va changer. La version future
donne la date d'application exacte (fournie par Légifrance, pas par l'IA). Si Légifrance
liste plusieurs versions futures (réforme en plusieurs étapes), chacune est annoncée.
"""
from __future__ import annotations

from datetime import date, timedelta

from .code_diff import diff_snapshots, extract_articles, fetch_article
from .perimetre import of as perimetre_of


def compute_upcoming(cfg, piste, db, today: str, today_snap: dict, log) -> dict:
    horizon = (date.fromisoformat(today) + timedelta(days=cfg.future_horizon_days)).isoformat()
    log(f"Changements à venir : table des matières au {horizon}…")
    future_snap = extract_articles(piste.code_toc(cfg.code_id, horizon), at_date=horizon)
    if len(future_snap) < 1000:
        log(f"Changements à venir : seulement {len(future_snap)} articles à la date future, partie ignorée "
            "(lance --probe pour diagnostiquer).")
        return {"new": [], "keys": set(), "complete": False, "horizon": horizon, "total": 0}

    diffs = diff_snapshots(today_snap, future_snap)
    perim = perimetre_of(cfg)
    diffs, out = perim.split_articles(diffs)
    if out:
        log(f"Changements à venir : {len(out)} article(s) hors de ton périmètre ignoré(s).")
    complete = len(diffs) <= cfg.max_article_changes
    if not complete:
        log(f"{len(diffs)} articles vont changer : seuls les {cfg.max_article_changes} premiers sont traités.")
    entries: list[dict] = []
    for d in diffs[: cfg.max_article_changes]:
        for e in _entries_for(piste, db, d, today):
            e["tags"] = d.get("tags") or []
            entries.append(e)
    keys = {(e["num"], e["future_key"]) for e in entries}
    new = [e for e in entries if not db.upcoming_exists(e["num"], e["future_key"])]
    new.sort(key=lambda e: (e.get("date_effet") or "9999", e["num"]))
    log(f"{len(entries)} changement(s) à venir d'ici le {horizon}, dont {len(new)} nouvellement annoncé(s).")
    return {"new": new, "keys": keys, "complete": complete, "horizon": horizon, "total": len(entries)}


def _entries_for(piste, db, d: dict, today: str) -> list[dict]:
    cur = fetch_article(piste, db, d.get("old_id")) or {}
    base = {"num": d["num"], "path": d.get("path"), "upcoming": True}

    if d["kind"] == "abrogé":
        return [{**base, "kind": "abrogé", "future_key": f"ABROG:{d['old_id']}", "old_id": d["old_id"],
                 "new_id": None, "date_effet": cur.get("date_fin"), "old_text": cur.get("texte"),
                 "new_text": None, "source": cur.get("source_fin")}]

    fut = fetch_article(piste, db, d["new_id"]) or {}
    # toutes les versions futures connues (ex. une étape en 2027, une autre en 2028)
    chain = [v for v in (fut.get("versions") or [])
             if v.get("date_debut") and v["date_debut"] > today and v["id"] != d.get("old_id")]
    chain.sort(key=lambda v: v["date_debut"])
    if not any(v["id"] == d["new_id"] for v in chain):
        chain.append({"id": d["new_id"], "date_debut": fut.get("date_debut")})
        chain.sort(key=lambda v: v.get("date_debut") or "9999")

    out, prev_id, prev_text = [], d.get("old_id"), cur.get("texte")
    for v in chain:
        art = fut if v["id"] == d["new_id"] else (fetch_article(piste, db, v["id"]) or {})
        out.append({**base, "kind": "créé" if prev_id is None else "modifié", "future_key": v["id"],
                    "old_id": prev_id, "new_id": v["id"], "date_effet": art.get("date_debut") or v.get("date_debut"),
                    "old_text": prev_text, "new_text": art.get("texte"), "source": art.get("source")})
        prev_id, prev_text = v["id"], art.get("texte")
    return out
