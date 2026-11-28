"""Point d'entrée : python -m veille.main [--since AAAA-MM-JJ] [--no-llm] [--no-email] [--probe]"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from . import prompts
from .code_diff import diff_snapshots, extract_articles, fetch_article, parse_article
from .config import Config, load_config
from .db import DB
from .jorf import extract_search_results, find_new_texts, text_content
from .llm import LLM
from .notify import send_email
from .perimetre import of as perimetre_of, parse_impact
from .report import build_html, build_markdown, fr_date, split_article_summaries, write_calendar, write_site
from .textutil import lf_date, truncate, word_diff_text
from .upcoming import compute_upcoming

try:
    PARIS = ZoneInfo("Europe/Paris")
except Exception:  # Windows sans le paquet tzdata : on retombe sur l'heure du système
    PARIS = datetime.now().astimezone().tzinfo


def log(msg: str) -> None:
    print(f"[{datetime.now(PARIS):%H:%M:%S}] {msg}", flush=True)


# --------------------------------------------------------------------------- articles modifiés
def collect_code_changes(cfg: Config, piste, db: DB, today: str) -> tuple[list[dict], list[dict], dict, bool]:
    log("Code du travail : récupération de la table des matières…")
    new_snap = extract_articles(piste.code_toc(cfg.code_id, today), at_date=today)
    if len(new_snap) < 1000:
        raise RuntimeError(
            f"Seulement {len(new_snap)} articles extraits de la table des matières : le format de réponse a "
            "probablement changé. Lance `python -m veille.main --probe` et regarde data/debug/toc.json."
        )
    old_snap = db.load_snapshot()
    if not old_snap:
        log(f"Premier passage : photo de référence enregistrée ({len(new_snap)} articles). "
            "Les modifications seront détectées à partir du prochain passage.")
        return [], [], new_snap, True
    changes, out = perimetre_of(cfg).split_articles(diff_snapshots(old_snap, new_snap))
    log(f"{len(changes) + len(out)} article(s) créé(s)/modifié(s)/abrogé(s) depuis le dernier passage, "
        f"dont {len(changes)} dans ton périmètre.")
    if len(changes) > cfg.max_article_changes:
        log(f"Plus de {cfg.max_article_changes} changements : seuls les {cfg.max_article_changes} premiers sont détaillés.")
    for ch in changes[: cfg.max_article_changes]:
        new_art = fetch_article(piste, db, ch.get("new_id"))
        old_art = fetch_article(piste, db, ch.get("old_id"))
        ch["new_text"] = (new_art or {}).get("texte")
        ch["old_text"] = (old_art or {}).get("texte")
        ch["date_debut"] = (new_art or {}).get("date_debut") or (old_art or {}).get("date_fin")
        ch["source"] = (new_art or {}).get("source") if new_art else (old_art or {}).get("source_fin")
    for ch in changes:
        ch["announced"] = db.announced_on(ch["kind"], ch.get("old_id"), ch.get("new_id"))
    for ch in out:
        ch["hors_perimetre"] = True
    return changes, out, new_snap, False


# --------------------------------------------------------------------------- synthèses IA
def _change_block(ch: dict) -> str:
    head = f"## Article {ch['num']} ({ch['kind']})"
    meta = "\n".join(x for x in (
        ch.get("path") and f"Emplacement : {ch['path']}",
        ch.get("upcoming") and f"Date d'application (à venir) : {ch.get('date_effet') or 'non précisée'}",
        not ch.get("upcoming") and ch.get("date_debut") and f"Date d'effet : {ch['date_debut']}",
        ch.get("source") and f"Texte modificateur : {ch['source']}",
    ) if x)
    if ch["kind"] == "modifié":
        body = "Diff :\n" + truncate(word_diff_text(ch.get("old_text") or "", ch.get("new_text") or ""), 4000)
    elif ch["kind"] == "créé":
        body = "Nouveau texte :\n" + truncate(ch.get("new_text") or "(texte indisponible)", 4000)
    else:
        body = "Texte abrogé :\n" + truncate(ch.get("old_text") or "(texte indisponible)", 2000)
    return f"{head}\n{meta}\n{body}"


def summarize_changes(llm: LLM, cfg: Config, changes: list[dict]) -> None:
    detailed = [c for c in changes if c.get("new_text") or c.get("old_text")]
    chunks, chunk, size = [], [], 0
    for ch in detailed:
        block = _change_block(ch)
        same_num = any(c["num"] == ch["num"] for c, _ in chunk)  # 2 étapes du même article : appels séparés
        if chunk and (size + len(block) > 12000 or len(chunk) >= 10 or same_num):
            chunks.append(chunk)
            chunk, size = [], 0
        chunk.append((ch, block))
        size += len(block)
    if chunk:
        chunks.append(chunk)
    system = prompts.SYSTEM.format(focus=cfg.focus)
    for group in chunks:
        if llm.calls >= llm.max_calls - 1:  # on garde un appel pour la synthèse finale
            break
        items = "\n\n".join(b for _, b in group)
        out = llm.chat(system, prompts.CODE_CHANGES.format(items=items, focus=cfg.focus), max_tokens=2500)
        by_num = split_article_summaries(out)
        for ch, _ in group:
            ch["summary"] = by_num.get(ch["num"])


def backfill_upcoming(llm: LLM, cfg: Config, piste, db: DB, today: str, skip: set | None = None) -> int:
    """Résume, en plus du travail de la semaine, quelques échéances déjà connues mais encore sans résumé
    (les plus proches d'abord). Au fil des passages, tout le calendrier finit par être résumé."""
    n = cfg.upcoming_backfill
    if n <= 0 or not llm.providers:
        return 0
    perim = perimetre_of(cfg)
    skip = skip or set()
    todo = [r for r in db.pending_upcoming(today)
            if not r.get("summary") and (r["num"], r["future_key"]) not in skip and perim.article_in_scope(r["num"])]
    todo = todo[:n]
    if not todo:
        return 0
    if llm.calls + 2 > llm.max_calls:
        log("Rattrapage des échéances : budget IA atteint, on reprendra au prochain passage.")
        return 0
    rest = sum(1 for r in db.pending_upcoming(today) if not r.get("summary")) - len(todo)
    log(f"Rattrapage : résumé de {len(todo)} échéance(s) du calendrier encore sans résumé "
        f"(il en restera {max(rest, 0)}).")
    items = []
    for r in todo:
        e = {**r, "old_id": r.get("current_id"), "new_id": r.get("future_id"), "upcoming": True}
        e["old_text"] = (fetch_article(piste, db, e["old_id"]) or {}).get("texte")
        e["new_text"] = (fetch_article(piste, db, e["new_id"]) or {}).get("texte")
        items.append(e)
    summarize_changes(llm, cfg, items)
    db.update_summaries([], [], items)
    db.commit()
    done = sum(1 for e in items if e.get("summary"))
    log(f"Rattrapage : {done}/{len(items)} échéance(s) résumée(s).")
    return done


NATURE_PRIORITE = {"LOI": 0, "ORDONNANCE": 1, "DECRET": 2, "ARRETE": 3}


def summarize_jorf(llm: LLM, cfg: Config, piste, items: list[dict]) -> None:
    """Résume en priorité les lois, ordonnances et décrets ; le reste n'est que listé si le budget IA est épuisé."""
    if not items:
        return
    if not llm.providers:
        log("JO : aucune IA configurée (LLM_BASE_URL / LLM_MODEL / LLM_API_KEY dans .env), textes listés sans résumé.")
        return
    system = prompts.SYSTEM.format(focus=cfg.focus)
    items.sort(key=lambda i: (NATURE_PRIORITE.get(str(i.get("nature") or "").upper(), 4), -(int((i.get("date") or "0").replace("-", "")))))
    total = len(items)
    for n, it in enumerate(items, 1):
        if not (llm.providers and llm.calls < llm.max_calls - 1):
            log(f"JO : budget IA atteint, les {total - n + 1} texte(s) restant(s) sont listés sans résumé "
                "(relance avec --resumer-ia pour les traiter).")
            break
        log(f"JO [{n}/{total}] {it['title'][:90]}")
        raw = piste.get_jorf_text(it["cid"])
        content, meta = text_content(raw)
        it["title"] = it["title"] or meta["title"]
        it["date"] = it.get("date") or meta["date"]
        if content:
            keep, reason, tags = perimetre_of(cfg).classify_content(it["title"], content, it.get("tags") or [])
            it["tags"] = tags
            if not keep:
                it["statut"], it["raison"] = "hors_perimetre", reason
                log(f"   -> écarté : {reason}")
                continue
        if not content:
            dbg = cfg.data_dir / "debug"
            dbg.mkdir(parents=True, exist_ok=True)
            (dbg / f"jorf_vide_{it['cid']}.json").write_text(json.dumps(raw, ensure_ascii=False, indent=1)[:2_000_000],
                                                             encoding="utf-8")
            log(f"   -> contenu du texte vide (réponse enregistrée dans data/debug/jorf_vide_{it['cid']}.json)")
            continue
        n_err = len(llm.errors)
        it["summary"] = llm.chat(
            system,
            prompts.JORF_TEXT.format(title=it["title"], date=it.get("date") or "?", nor=meta.get("nor") or "?",
                                     content=content, focus=cfg.focus,
                                     tags=", ".join(it.get("tags") or []) or "aucun"),
        )
        if not it["summary"]:
            log(f"   -> pas de réponse de l'IA : {' | '.join(llm.errors[n_err:])[:300] or 'réponse vide ou quota saturé'}")


def classify_jorf(cfg: Config, items: list[dict]) -> tuple[list[dict], list[dict]]:
    """Premier filtre, sur le titre (conventions collectives, mots-clés, exclusions)."""
    perim = perimetre_of(cfg)
    kept, out = [], []
    for it in items:
        keep, reason, tags = perim.classify_title(it.get("title") or "")
        it["tags"] = tags
        if keep:
            it["statut"] = "pertinent"
            kept.append(it)
        else:
            it["statut"], it["raison"] = "hors_perimetre", reason
            out.append(it)
    return kept, out


_ORDER = {"Fort": 0, "Moyen": 1, "Faible": 2}


def finalize_jorf(items: list[dict]) -> tuple[list[dict], list[dict]]:
    """Après les résumés : les textes jugés « Impact : Aucun » par l'IA passent dans les écartés."""
    pert, out = [], []
    for it in items:
        if it.get("statut") == "pertinent" and it.get("summary"):
            it["impact"] = parse_impact(it["summary"])
            if it["impact"] == "Aucun":
                it["statut"], it["raison"] = "sans_impact", "jugé sans impact par l'IA"
        (pert if it.get("statut") == "pertinent" else out).append(it)
    pert.sort(key=lambda i: _ORDER.get(i.get("impact"), 3))
    return pert, out


def rank_changes(changes: list[dict]) -> None:
    for ch in changes:
        ch["impact"] = parse_impact(ch.get("summary"))


def make_digest(llm: LLM, cfg: Config, jorf_items, changes, upcoming, reminders) -> str | None:
    parts = [f"### {i['title']} (JO)\n{i['summary']}" for i in jorf_items if i.get("summary")]
    parts += [f"### Article {r['num']} — RAPPEL : s'applique le {fr_date(r.get('date_effet'))}\n{r['summary']}"
              for r in reminders if r.get("summary")]
    parts += [f"### Article {c['num']} — à venir, s'appliquera le {fr_date(c.get('date_effet'))}\n{c['summary']}"
              for c in upcoming if c.get("summary")]
    parts += [f"### Article {c['num']} — {c['kind']} depuis la dernière veille\n{c['summary']}" for c in changes if c.get("summary")]
    if not parts or not llm.enabled:
        return None
    return llm.chat(prompts.SYSTEM.format(focus=cfg.focus),
                    prompts.DIGEST.format(items=truncate("\n\n".join(parts), 30000), focus=cfg.focus), max_tokens=1200)


# --------------------------------------------------------------------------- run
def run(cfg: Config, piste, llm: LLM, since: str | None = None, send: bool = True, today: str | None = None) -> dict:
    today = today or datetime.now(PARIS).date().isoformat()
    db = DB(cfg.db_path)
    try:
        changes, changes_out, new_snap, baseline = collect_code_changes(cfg, piste, db, today)

        up = {"new": [], "keys": set(), "complete": False, "total": 0}
        if cfg.future_horizon_days > 0:
            try:
                up = compute_upcoming(cfg, piste, db, today, new_snap, log)
            except Exception as e:  # cette partie ne doit pas bloquer le reste de la veille
                log(f"Changements à venir : échec ({e}). La veille continue sans cette partie.")
        upcoming = up["new"]
        until = (date.fromisoformat(today) + timedelta(days=cfg.reminder_days)).isoformat()
        reminders = db.due_reminders(today, until) if cfg.reminder_days > 0 else []
        if 0 < cfg.reminder_days < 7:
            log(f"Attention : REMINDER_DAYS={cfg.reminder_days} < 7. Avec une veille hebdomadaire, certains rappels "
                "tomberont entre deux passages.")
        if reminders:
            log(f"{len(reminders)} rappel(s) : changement(s) applicable(s) d'ici le {until}.")

        start = since or db.get_meta("jorf_last_end") or (date.fromisoformat(today) - timedelta(days=7)).isoformat()
        log(f"Journal officiel : recherche des textes du {start} au {today}…")
        all_jorf = find_new_texts(piste, db, start, today, cfg.jorf_phrases, cfg.jorf_exclude)
        jorf_items, jorf_out = classify_jorf(cfg, all_jorf)
        log(f"{len(all_jorf)} nouveau(x) texte(s) au JO, dont {len(jorf_items)} retenu(s) d'après leur titre.")

        if not llm.providers:
            log("Aucun LLM configuré : rapport sans synthèse IA.")
        summarize_jorf(llm, cfg, piste, jorf_items)
        jorf_items, jorf_out2 = finalize_jorf(jorf_items)
        jorf_out += jorf_out2
        if llm.providers:
            if changes:
                log(f"Résumés IA : {len(changes)} article(s) modifié(s)…")
            summarize_changes(llm, cfg, changes)
            if upcoming:
                log(f"Résumés IA : {len(upcoming)} changement(s) à venir…")
            summarize_changes(llm, cfg, upcoming)
            log("Synthèse « À retenir »…")
        rank_changes(changes)
        rank_changes(upcoming)
        digest = make_digest(llm, cfg, jorf_items, changes, upcoming, reminders)
        if llm.errors:
            log("Erreurs LLM : " + " | ".join(llm.errors[:5]))

        report_name = None
        if jorf_items or changes or upcoming or reminders:
            report_name = write_report(cfg, today, digest, jorf_items, changes, upcoming, reminders, send,
                                       jorf_out, changes_out)
        else:
            log("Rien de pertinent depuis la dernière veille"
                + (f" ({len(jorf_out) + len(changes_out)} élément(s) hors périmètre écarté(s))."
                   if jorf_out or changes_out else "."))

        # on n'enregistre l'état qu'une fois tout traité (en cas de plantage, on recommence au prochain passage)
        for it in jorf_items + jorf_out:
            db.save_jorf(it, today)
        for ch in changes + changes_out:
            db.save_code_change(today, ch)
        for e in upcoming:
            # déjà dans la fenêtre de rappel le jour de l'annonce : pas de rappel en double le lendemain
            db.save_upcoming(e, today, reminded=bool(e.get("date_effet") and e["date_effet"] <= until))
        db.mark_reminded(reminders)
        db.refresh_upcoming_status(today, up["keys"], up["complete"])
        db.save_snapshot(new_snap)
        db.set_meta("jorf_last_end", today)
        db.set_meta("last_run", datetime.now(PARIS).isoformat(timespec="seconds"))
        db.log_run(today, len(changes), len(jorf_items), llm.calls, report_name)
        db.commit()

        backfill_upcoming(llm, cfg, piste, db, today)
        pending = db.pending_upcoming(today)
        write_calendar(cfg.docs_dir, pending, today, cfg.future_horizon_days)
        write_site(cfg.docs_dir, cfg.site_url, pending, today)
        (cfg.data_dir / "last_run.txt").write_text(
            f"{datetime.now(PARIS).isoformat(timespec='seconds')} jo={len(jorf_items)} articles={len(changes)} "
            f"a_venir_nouveaux={len(upcoming)} rappels={len(reminders)} llm_calls={llm.calls}"
            f"{' (référence initiale)' if baseline else ''}\n",
            encoding="utf-8",
        )
        return {"baseline": baseline, "changes": len(changes), "jorf": len(jorf_items), "upcoming_new": len(upcoming),
                "upcoming_total": up["total"], "reminders": len(reminders), "llm_calls": llm.calls,
                "report": report_name}
    finally:
        db.close()


def write_report(cfg: Config, today: str, digest, jorf_items, changes, upcoming, reminders, send: bool,
                 jorf_out=(), changes_out=()) -> str:
    md_text = build_markdown(today, digest, jorf_items, changes, upcoming, reminders, jorf_out, changes_out)
    html_text = build_html(today, digest, jorf_items, changes, cfg.site_url, upcoming, reminders, jorf_out, changes_out)
    cfg.reports_dir.mkdir(parents=True, exist_ok=True)
    (cfg.docs_dir / "rapports").mkdir(parents=True, exist_ok=True)
    (cfg.reports_dir / f"{today}.md").write_text(md_text, encoding="utf-8")
    site_html = build_html(today, digest, jorf_items, changes, cfg.site_url, upcoming, reminders, jorf_out,
                           changes_out, for_site=True)
    (cfg.docs_dir / "rapports" / f"{today}.html").write_text(site_html, encoding="utf-8")
    log(f"Rapport écrit : reports/{today}.md et docs/rapports/{today}.html")
    if send:
        bits = [f"{len(jorf_items)} texte(s) JO", f"{len(changes)} article(s)"]
        if upcoming:
            bits.append(f"{len(upcoming)} à venir")
        if reminders:
            bits.append(f"{len(reminders)} rappel(s)")
        try:
            if send_email(cfg, f"Veille Code du travail du {fr_date(today)} — {', '.join(bits)}", md_text, html_text):
                log(f"Email envoyé à {', '.join(cfg.mail_to)}")
        except Exception as e:  # l'email ne doit jamais faire échouer la veille
            log(f"Échec de l'envoi de l'email : {e}")
    return f"{today}.md"


# --------------------------------------------------------------------------- reprise IA
def resume_llm(cfg: Config, piste, llm: LLM, day: str | None = None, send: bool = True) -> dict:
    """Refait seulement la partie IA d'une veille déjà enregistrée (par défaut la dernière) :
    aucune recherche au JO ni table des matières. Seul le contenu des textes du JO à résumer
    est retéléchargé (les textes des articles sont déjà en cache)."""
    db = DB(cfg.db_path)
    try:
        day = day or db.last_run_date()
        if not day:
            log("Aucune veille enregistrée : lance d'abord python -m veille.main")
            return {}
        if not llm.providers:
            log("Aucune IA configurée (LLM_BASE_URL / LLM_MODEL / LLM_API_KEY dans .env).")
            return {}
        perim = perimetre_of(cfg)
        jorf_items, jorf_out = classify_jorf(cfg, db.jorf_by_day(day))
        changes, changes_out = perim.split_articles(db.code_changes_by_day(day))
        upcoming, _ = perim.split_articles(db.upcoming_by_day(day))
        reminders = [r for r in db.reminded_around(day, cfg.reminder_days) if perim.article_in_scope(r["num"])]
        log(f"Reprise IA de la veille du {day} : {len(jorf_items)} texte(s) JO retenu(s) ({len(jorf_out)} écarté(s)), "
            f"{len(changes)} article(s) modifié(s), {len(upcoming)} changement(s) à venir.")

        for ch in changes:
            new_art = fetch_article(piste, db, ch.get("new_id"))
            old_art = fetch_article(piste, db, ch.get("old_id"))
            ch["new_text"] = (new_art or {}).get("texte")
            ch["old_text"] = (old_art or {}).get("texte")
            ch["date_debut"] = (new_art or {}).get("date_debut") or (old_art or {}).get("date_fin")
            ch["source"] = (new_art or {}).get("source") if new_art else (old_art or {}).get("source_fin")
            ch["announced"] = db.announced_on(ch["kind"], ch.get("old_id"), ch.get("new_id"))
        for e in upcoming:
            e["old_text"] = (fetch_article(piste, db, e.get("old_id")) or {}).get("texte")
            e["new_text"] = (fetch_article(piste, db, e.get("new_id")) or {}).get("texte")

        summarize_jorf(llm, cfg, piste, [i for i in jorf_items if not i.get("summary")])
        jorf_items, jorf_out2 = finalize_jorf(jorf_items)
        jorf_out += jorf_out2
        todo = [c for c in changes if not c.get("summary")]
        if todo:
            log(f"Résumés IA : {len(todo)} article(s) modifié(s)…")
        summarize_changes(llm, cfg, todo)
        todo = [e for e in upcoming if not e.get("summary")]
        if todo:
            log(f"Résumés IA : {len(todo)} changement(s) à venir…")
        summarize_changes(llm, cfg, todo)
        log("Synthèse « À retenir »…")
        rank_changes(changes)
        rank_changes(upcoming)
        digest = make_digest(llm, cfg, jorf_items, changes, upcoming, reminders)
        if llm.errors:
            log("Erreurs LLM : " + " | ".join(llm.errors[:5]))

        db.update_summaries(jorf_items + jorf_out, changes, upcoming)
        db.commit()
        backfill_upcoming(llm, cfg, piste, db, datetime.now(PARIS).date().isoformat())
        report = None
        if jorf_items or changes or upcoming or reminders:
            report = write_report(cfg, day, digest, jorf_items, changes, upcoming, reminders, send,
                                  jorf_out, changes_out)
        now = datetime.now(PARIS).date().isoformat()
        pending = db.pending_upcoming(now)
        write_calendar(cfg.docs_dir, pending, now, cfg.future_horizon_days)
        write_site(cfg.docs_dir, cfg.site_url, pending, now)
        done = sum(1 for x in jorf_items + changes + upcoming if x.get("summary"))
        return {"jour": day, "resumes": done, "sur": len(jorf_items) + len(changes) + len(upcoming),
                "llm_calls": llm.calls, "report": report}
    finally:
        db.close()


# --------------------------------------------------------------------------- probe
def probe(cfg: Config, piste, llm: LLM) -> None:
    """Teste chaque brique et sauvegarde les réponses brutes dans data/debug/ pour diagnostic."""
    dbg = cfg.data_dir / "debug"
    dbg.mkdir(parents=True, exist_ok=True)
    today = datetime.now(PARIS).date().isoformat()

    def dump(name, data):
        (dbg / name).write_text(json.dumps(data, ensure_ascii=False, indent=1)[:5_000_000], encoding="utf-8")

    def toc_stats(toc) -> str:
        etats, dated = Counter(), 0
        def walk(n):
            nonlocal dated
            if isinstance(n, list):
                for c in n:
                    walk(c)
            elif isinstance(n, dict):
                if str(n.get("id") or "").startswith("LEGIARTI"):
                    etats[n.get("etat")] += 1
                    dated += bool(n.get("dateDebut") or n.get("dateFin"))
                for v in n.values():
                    if isinstance(v, (list, dict)):
                        walk(v)
        walk(toc)
        return f"états {dict(etats.most_common(6))}, {dated} nœud(s) daté(s)"

    try:
        print("1) OAuth + ping PISTE :", piste.ping())
    except Exception as e:
        print(f"1) Ping PISTE : ÉCHEC\n   {e}\n   On essaie quand même la suite…")
    try:
        toc = piste.code_toc(cfg.code_id, today)
    except Exception as e:
        print(f"2) Table des matières : ÉCHEC\n   {e}")
        return
    dump("toc.json", toc)
    snap = extract_articles(toc, at_date=today)
    print(f"2) Table des matières : {len(snap)} articles en vigueur extraits (attendu : ~10 000+) ; {toc_stats(toc)}")
    if snap:
        num, first = next(iter(snap.items()))
        art = piste.get_article(first["id"])
        dump("article.json", art)
        parsed = parse_article(art)
        print(f"3) Article {num} : {len(parsed['texte'])} caractères, en vigueur le {parsed['date_debut']}, "
              f"{len(parsed['versions'])} version(s) listée(s), source : {parsed['source']}")

    if cfg.future_horizon_days > 0 and snap:
        horizon = (date.fromisoformat(today) + timedelta(days=cfg.future_horizon_days)).isoformat()
        ftoc = piste.code_toc(cfg.code_id, horizon)
        dump("toc_futur.json", ftoc)
        fsnap = extract_articles(ftoc, at_date=horizon)
        diffs = diff_snapshots(snap, fsnap)
        print(f"4) Table des matières au {horizon} : {len(fsnap)} articles ; {toc_stats(ftoc)}")
        print(f"   -> {len(diffs)} article(s) qui vont changer d'ici là "
              "(0 peut vouloir dire que l'API ignore les dates futures)")
        for d in diffs[:5]:
            aid = d.get("new_id") or d.get("old_id")
            a = parse_article(piste.get_article(aid))
            when = a["date_debut"] if d["kind"] != "abrogé" else a["date_fin"]
            print(f"   - {d['num']} ({d['kind']}) : s'applique le {when} — {(a['source'] or '')[:80]}")
    else:
        print("4) Changements à venir : désactivés (FUTURE_HORIZON_DAYS=0)")

    start = (date.fromisoformat(today) - timedelta(days=14)).isoformat()
    res = piste.search_jorf(cfg.jorf_phrases[0], start, today, page_size=20)
    dump("jorf_search.json", res)
    items = extract_search_results(res)
    print(f"5) Recherche JO ('{cfg.jorf_phrases[0]}', 14 derniers jours) : {len(items)} résultat(s)")
    for it in items[:5]:
        print(f"   - {it['date']} {it['title'][:110]}")
    if items:
        txt = piste.get_jorf_text(items[0]["cid"])
        dump("jorf_text.json", txt)
        content, _ = text_content(txt)
        print(f"6) Texte JO {items[0]['cid']} : {len(content)} caractères extraits")
    if llm.providers:
        out = llm.chat("Tu réponds en une phrase.", "Dis bonjour et donne ton nom de modèle.", max_tokens=60)
        print(f"7) LLM ({llm.providers[0].model}) :", out or f"ÉCHEC {llm.errors}")
    else:
        print("7) LLM : aucun fournisseur configuré")
    print(f"Réponses brutes enregistrées dans {dbg}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Veille automatique du Code du travail")
    ap.add_argument("--since", help="Date de début pour la recherche au JO (AAAA-MM-JJ), ex. pour un rattrapage")
    ap.add_argument("--no-llm", action="store_true", help="Ne pas appeler d'IA (rapport brut)")
    ap.add_argument("--no-email", action="store_true", help="Ne pas envoyer d'email")
    ap.add_argument("--probe", action="store_true", help="Tester la connexion et sauvegarder les réponses brutes")
    ap.add_argument("--resumer-ia", nargs="?", const="", metavar="AAAA-MM-JJ", dest="resume",
                    help="Refaire seulement les résumés IA de la dernière veille (ou de la date donnée), sans nouvelle recherche")
    args = ap.parse_args(argv)

    from .piste import Piste

    cfg = load_config()
    piste = Piste(cfg.piste_client_id, cfg.piste_client_secret, sandbox=cfg.piste_sandbox)
    llm = LLM([] if args.no_llm else cfg.providers, max_calls=cfg.max_llm_calls)
    if args.probe:
        probe(cfg, piste, llm)
        return 0
    if args.resume is not None:
        result = resume_llm(cfg, piste, llm, day=args.resume or None, send=not args.no_email)
    else:
        result = run(cfg, piste, llm, since=args.since, send=not args.no_email)
    if llm.used:
        log("Modèles utilisés : " + ", ".join(f"{m} ×{n}" for m, n in llm.used.items()))
    log(f"Terminé : {result}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
