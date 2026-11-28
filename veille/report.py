"""Génération du rapport : Markdown (archive), HTML (page web + email), calendrier et flux RSS."""
from __future__ import annotations

import html
import re
from datetime import date, datetime
from email.utils import format_datetime
from pathlib import Path

import markdown as md

from .textutil import word_diff_html

LF = "https://www.legifrance.gouv.fr"
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre"]

CSS = """
:root{--fg:#1d1d1f;--muted:#6b6b70;--bg:#fff;--card:#f6f6f8;--accent:#0b5cad;--del:#fde2e1;--ins:#dcf5e3;--soon:#fff1d6}
@media (prefers-color-scheme:dark){:root{--fg:#ececf0;--muted:#a0a0a8;--bg:#16161a;--card:#202027;--accent:#6aa9ff;--del:#4a2222;--ins:#1f3d29;--soon:#3d3219}}
*{box-sizing:border-box}body{font:16px/1.55 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:var(--fg);background:var(--bg);max-width:860px;margin:0 auto;padding:24px 18px 60px}
h1{font-size:1.6rem;margin:.2rem 0}h2{font-size:1.2rem;margin-top:2.2rem;border-bottom:1px solid var(--card);padding-bottom:.3rem}
h3{font-size:1.02rem;margin:1.2rem 0 .3rem}a{color:var(--accent)}.muted{color:var(--muted);font-size:.9rem}
.card{background:var(--card);border-radius:10px;padding:14px 16px;margin:14px 0}.card h3{margin-top:0}
.card.soon{background:var(--soon)}
.tag{display:inline-block;font-size:.75rem;padding:1px 8px;border-radius:99px;background:var(--bg);margin-right:6px}
.tag.date{font-weight:600}.tag.pop{background:var(--ins)}.tag.imp-Fort{background:#f5c2c0;color:#5c1010}.tag.imp-Moyen{background:var(--soon)}.tag.imp-Faible{opacity:.75}ul.ecartes{font-size:.88rem;color:var(--muted);padding-left:18px}ul.ecartes li{margin:3px 0}
details{margin-top:8px}summary{cursor:pointer;color:var(--muted);font-size:.9rem}
.diff{font-size:.88rem;line-height:1.5;background:var(--bg);padding:10px;border-radius:8px;margin-top:6px}
del{background:var(--del);text-decoration:line-through}ins{background:var(--ins);text-decoration:none}
.warn{font-size:.85rem;color:var(--muted);border-left:3px solid var(--accent);padding-left:10px;margin-top:2rem}
ul.reports{list-style:none;padding:0}ul.reports li{padding:8px 0;border-bottom:1px solid var(--card)}
.nav a{margin-right:14px}
"""

DISCLAIMER = (
    "Synthèse générée automatiquement par IA à partir des textes officiels : elle peut contenir des erreurs. "
    "Les dates d'application viennent de Légifrance. Vérifie toujours sur Légifrance (liens fournis) avant toute décision."
)
NO_SUMMARY = "_Pas de synthèse disponible._"


def _md(text: str | None) -> str:
    return md.markdown(text or "", extensions=["extra", "sane_lists"])


def article_url(article_id: str | None) -> str | None:
    return f"{LF}/codes/article_lc/{article_id}" if article_id else None


def jorf_url(cid: str) -> str:
    return f"{LF}/jorf/id/{cid}"


def fr_date(iso: str | None) -> str:
    if not iso:
        return "date non précisée"
    try:
        d = date.fromisoformat(iso[:10])
    except ValueError:
        return iso
    return f"{d.day}{'er' if d.day == 1 else ''} {MOIS[d.month - 1]} {d.year}"


def days_until(iso: str | None, today: str) -> int | None:
    try:
        return (date.fromisoformat(iso[:10]) - date.fromisoformat(today)).days
    except (TypeError, ValueError):
        return None


def split_article_summaries(text: str | None) -> dict[str, str]:
    """Découpe la réponse LLM '### Article L1234-5 …' en {num: résumé}."""
    out: dict[str, str] = {}
    if not text:
        return out
    parts = re.split(r"^###\s*Article\s+", text, flags=re.M)
    for part in parts[1:]:
        head, _, body = part.partition("\n")
        num = head.strip().strip("*: ").split()[0] if head.strip() else ""
        if num:
            out[num] = body.strip()
    return out


ACTION = {"modifié": "modification", "créé": "création", "abrogé": "abrogation"}


# ---------------------------------------------------------------- Markdown
def build_markdown(run_date: str, digest: str | None, jorf_items: list[dict], changes: list[dict],
                   upcoming: list[dict] = (), reminders: list[dict] = (), jorf_out=(), changes_out=()) -> str:
    lines = [f"# Veille Code du travail — {run_date}", ""]
    if digest:
        lines += ["## À retenir", "", digest, ""]
    if reminders:
        lines += [f"## Rappels : s'applique bientôt ({len(reminders)})", ""]
        for r in reminders:
            n = days_until(r.get("date_effet"), run_date)
            url = article_url(r.get("future_id") or r.get("current_id"))
            lines += [f"### Article {r['num']} — {ACTION.get(r['kind'], r['kind'])} le {fr_date(r.get('date_effet'))}"
                      f" (dans {n} jour{'s' if n and n > 1 else ''})", f"[Voir sur Légifrance]({url})" if url else "",
                      "", r.get("summary") or NO_SUMMARY, ""]
    if jorf_items:
        lines += [f"## Nouveaux textes au Journal officiel ({len(jorf_items)})", ""]
        for it in jorf_items:
            lines += [f"### [{it['title']}]({jorf_url(it['cid'])})",
                      f"_Publié le {it.get('date') or '?'}_ {_md_badges(it)}", ""]
            lines += [it.get("summary") or NO_SUMMARY, ""]
    if upcoming:
        lines += [f"## Changements à venir, nouvellement annoncés ({len(upcoming)})", ""]
        lines += [_md_change(ch, upcoming=True) for ch in upcoming]
    if changes:
        lines += [f"## Articles du Code du travail modifiés depuis la dernière veille ({len(changes)})", ""]
        lines += [_md_change(ch) for ch in changes]
    if jorf_out or changes_out:
        lines += ["## Écartés (hors périmètre)", ""]
        lines += [f"- [{i.get('title') or i['cid']}]({jorf_url(i['cid'])}) — {i.get('raison') or 'hors périmètre'}"
                  for i in jorf_out]
        lines += [f"- Article {c['num']} ({c['kind']})" for c in changes_out]
        lines.append("")
    lines += ["---", f"_{DISCLAIMER}_", ""]
    return "\n".join(lines)


def _md_change(ch: dict, upcoming: bool = False) -> str:
    url = article_url(ch.get("new_id") or ch.get("old_id"))
    if upcoming:
        head = f"### Article {ch['num']} — {ACTION[ch['kind']]} le {fr_date(ch.get('date_effet'))}"
        when = None
    else:
        head = f"### Article {ch['num']} — {ch['kind']}"
        when = ch.get("date_debut") and f"en vigueur le {ch['date_debut']}"
    meta = [x for x in (ch.get("path"), when, ch.get("source"),
                        ch.get("announced") and f"annoncé le {ch['announced']}") if x]
    out = [head, (f"[Voir sur Légifrance]({url}) " if url else "") + _md_badges(ch)]
    if meta:
        out.append("_" + " · ".join(meta) + "_")
    out += ["", ch.get("summary") or NO_SUMMARY, ""]
    return "\n".join(out)


# ---------------------------------------------------------------- HTML
def _tags(*values, date_tag: str | None = None) -> str:
    out = "".join(f"<span class='tag'>{html.escape(v)}</span>" for v in values if v)
    if date_tag:
        out += f"<span class='tag date'>{html.escape(date_tag)}</span>"
    return f"<div>{out}</div>"


def _badges(item: dict) -> str:
    out = "".join(f"<span class='tag pop'>{html.escape(t)}</span>" for t in (item.get("tags") or []))
    if item.get("impact"):
        out += f"<span class='tag imp-{item['impact']}'>Impact {html.escape(item['impact'].lower())}</span>"
    return f"<div>{out}</div>" if out else ""


def _md_badges(item: dict) -> str:
    bits = list(item.get("tags") or [])
    if item.get("impact"):
        bits.append(f"impact {item['impact'].lower()}")
    return f"`{' · '.join(bits)}`" if bits else ""


def _html_ecartes(jorf_out, changes_out) -> str:
    esc = html.escape
    parts = []
    if jorf_out:
        lis = "".join(f"<li><a href='{jorf_url(i['cid'])}'>{esc(i.get('title') or i['cid'])}</a> — "
                      f"{esc(i.get('raison') or 'hors périmètre')}</li>" for i in jorf_out)
        parts.append(f"<details><summary>{len(jorf_out)} texte(s) du JO écarté(s) (hors périmètre ou sans impact)"
                     f"</summary><ul class='ecartes'>{lis}</ul></details>")
    if changes_out:
        lis = "".join(f"<li><a href='{article_url(c.get('new_id') or c.get('old_id'))}'>Article {esc(c['num'])}</a> "
                      f"({esc(c['kind'])})</li>" for c in changes_out)
        parts.append(f"<details><summary>{len(changes_out)} article(s) du Code modifié(s) hors de ton périmètre"
                     f"</summary><ul class='ecartes'>{lis}</ul></details>")
    if not parts:
        return ""
    return ("<h2>Écartés</h2><p class='muted'>Non détaillés car hors de ton périmètre "
            "(réglable dans perimetre.toml). Garde un œil dessus les premières semaines.</p>" + "".join(parts))


def _diff_block(ch: dict) -> str:
    esc = html.escape
    if ch["kind"] == "modifié" and (ch.get("old_text") or ch.get("new_text")):
        return (f"<details><summary>Voir le texte avant / après</summary>"
                f"<div class='diff'>{word_diff_html(ch.get('old_text') or '', ch.get('new_text') or '')}</div></details>")
    if ch["kind"] == "créé" and ch.get("new_text"):
        return f"<details><summary>Voir le texte</summary><div class='diff'><ins>{esc(ch['new_text'])}</ins></div></details>"
    if ch["kind"] == "abrogé" and ch.get("old_text"):
        return f"<details><summary>Voir le texte abrogé</summary><div class='diff'><del>{esc(ch['old_text'])}</del></div></details>"
    return ""


def _change_card(ch: dict, upcoming: bool = False) -> str:
    esc = html.escape
    url = article_url(ch.get("new_id") or ch.get("old_id"))
    link = f"<a href='{url}'>Article {esc(ch['num'])}</a>" if url else f"Article {esc(ch['num'])}"
    if upcoming:
        tags = _tags(ACTION[ch["kind"]], date_tag=f"s'applique le {fr_date(ch.get('date_effet'))}")
    else:
        tags = _tags(ch["kind"], ch.get("date_debut") and f"en vigueur le {ch['date_debut']}",
                     ch.get("announced") and f"annoncé le {ch['announced']}")
    meta = " · ".join(esc(x) for x in (ch.get("path"), ch.get("source") and f"Source : {ch['source']}") if x)
    return (f"<div class='card'><h3>{link}</h3>{tags}{_badges(ch)}<p class='muted'>{meta}</p>"
            f"{_md(ch.get('summary') or NO_SUMMARY)}{_diff_block(ch)}</div>")


def _reminder_card(r: dict, today: str) -> str:
    esc = html.escape
    n = days_until(r.get("date_effet"), today)
    url = article_url(r.get("future_id") or r.get("current_id"))
    link = f"<a href='{url}'>Article {esc(r['num'])}</a>" if url else f"Article {esc(r['num'])}"
    tags = _tags(ACTION.get(r["kind"], r["kind"]), r.get("first_seen") and f"annoncé le {r['first_seen']}",
                 date_tag=f"le {fr_date(r.get('date_effet'))} (J-{n})")
    meta = " · ".join(esc(x) for x in (r.get("path"), r.get("source") and f"Source : {r['source']}") if x)
    return (f"<div class='card soon'><h3>{link}</h3>{tags}<p class='muted'>{meta}</p>"
            f"{_md(r.get('summary') or NO_SUMMARY)}</div>")


def build_html(run_date: str, digest: str | None, jorf_items: list[dict], changes: list[dict],
               site_url: str | None = None, upcoming: list[dict] = (), reminders: list[dict] = (),
               jorf_out=(), changes_out=()) -> str:
    esc = html.escape
    counts = [f"{len(jorf_items)} texte(s) au JO", f"{len(changes)} article(s) modifié(s)",
              f"{len(upcoming)} changement(s) à venir annoncé(s)"]
    if reminders:
        counts.append(f"{len(reminders)} rappel(s)")
    body = [f"<h1>Veille Code du travail</h1><p class='muted'>{esc(run_date)} · {' · '.join(counts)}</p>"]
    if digest:
        body.append(f"<h2>À retenir</h2><div class='card'>{_md(digest)}</div>")
    if reminders:
        body.append("<h2>Rappels : s'applique bientôt</h2>")
        body += [_reminder_card(r, run_date) for r in reminders]
    if jorf_items:
        body.append("<h2>Nouveaux textes au Journal officiel</h2>")
        for it in jorf_items:
            body.append(
                f"<div class='card'><h3><a href='{jorf_url(it['cid'])}'>{esc(it['title'])}</a></h3>"
                f"{_tags(it.get('nature'), it.get('date'))}{_badges(it)}{_md(it.get('summary') or NO_SUMMARY)}</div>"
            )
    if upcoming:
        body.append("<h2>Changements à venir, nouvellement annoncés</h2>"
                    "<p class='muted'>Publiés au Journal officiel mais pas encore applicables.</p>")
        body += [_change_card(ch, upcoming=True) for ch in upcoming]
    if changes:
        body.append("<h2>Articles du Code du travail modifiés depuis la dernière veille</h2>")
        body += [_change_card(ch) for ch in changes]
    body.append(_html_ecartes(jorf_out, changes_out))
    if site_url:
        body.append(f"<p class='muted nav'><a href='{site_url}/'>Tous les rapports</a>"
                    f"<a href='{site_url}/a-venir.html'>Calendrier des échéances</a></p>")
    body.append(f"<p class='warn'>{esc(DISCLAIMER)}</p>")
    return _page(f"Veille Code du travail — {run_date}", "\n".join(body))


def _page(title: str, body: str) -> str:
    return (f"<!DOCTYPE html><html lang='fr'><head><meta charset='utf-8'>"
            f"<meta name='viewport' content='width=device-width,initial-scale=1'><title>{html.escape(title)}</title>"
            f"<style>{CSS}</style></head><body>{body}</body></html>")


# ---------------------------------------------------------------- calendrier
def write_calendar(docs_dir: Path, rows: list[dict], today: str, horizon_days: int) -> None:
    esc = html.escape
    docs_dir.mkdir(parents=True, exist_ok=True)
    body = ["<p class='nav muted'><a href='index.html'>← Rapports</a></p>",
            "<h1>Calendrier des échéances</h1>",
            f"<p class='muted'>Changements du Code du travail déjà publiés mais pas encore applicables "
            f"(horizon : {horizon_days // 365} ans) · {len(rows)} échéance(s) · mis à jour le {fr_date(today)}</p>"]
    if not rows:
        body.append("<p>Aucun changement à venir détecté pour l'instant.</p>")
    month = None
    for r in rows:
        d = r.get("date_effet")
        m = d[:7] if d else "?"
        if m != month:
            month = m
            label = f"{MOIS[int(m[5:7]) - 1].capitalize()} {m[:4]}" if d else "Date non précisée"
            body.append(f"<h2>{label}</h2>")
        n = days_until(d, today)
        soon = n is not None and n <= 30
        url = article_url(r.get("future_id") or r.get("current_id"))
        link = f"<a href='{url}'>Article {esc(r['num'])}</a>" if url else f"Article {esc(r['num'])}"
        summary = (f"<details><summary>Synthèse</summary>{_md(r['summary'])}</details>" if r.get("summary") else "")
        meta = " · ".join(esc(x) for x in (r.get("path"), r.get("source") and f"Source : {r['source']}") if x)
        body.append(
            f"<div class='card{' soon' if soon else ''}'><h3>{link}</h3>"
            f"{_tags(ACTION.get(r['kind'], r['kind']), date_tag=f'{fr_date(d)}' + (f' (J-{n})' if n is not None else ''))}"
            f"<p class='muted'>{meta}</p>{summary}</div>"
        )
    body.append(f"<p class='warn'>{esc(DISCLAIMER)}</p>")
    (docs_dir / "a-venir.html").write_text(_page("Calendrier des échéances — Code du travail", "\n".join(body)),
                                          encoding="utf-8")


# ---------------------------------------------------------------- site + RSS
def write_site(docs_dir: Path, site_url: str | None) -> None:
    docs_dir.mkdir(parents=True, exist_ok=True)
    reports = sorted((docs_dir / "rapports").glob("*.html"), reverse=True)
    items = "".join(f"<li><a href='rapports/{p.name}'>{p.stem}</a></li>" for p in reports) or "<li>Aucun rapport pour l'instant.</li>"
    nav = "<p class='muted nav'><a href='a-venir.html'>Calendrier des échéances</a><a href='feed.xml'>Flux RSS</a></p>"
    (docs_dir / "index.html").write_text(
        _page("Veille Code du travail", f"<h1>Veille Code du travail</h1>{nav}<ul class='reports'>{items}</ul>"),
        encoding="utf-8",
    )
    base = site_url or ""
    entries = []
    for p in reports[:30]:
        d = datetime.strptime(p.stem, "%Y-%m-%d")
        link = f"{base}/rapports/{p.name}" if base else f"rapports/{p.name}"
        entries.append(
            f"<item><title>Veille Code du travail — {p.stem}</title><link>{html.escape(link)}</link>"
            f"<guid isPermaLink='false'>veille-{p.stem}</guid><pubDate>{format_datetime(d)}</pubDate></item>"
        )
    (docs_dir / "feed.xml").write_text(
        "<?xml version='1.0' encoding='UTF-8'?><rss version='2.0'><channel>"
        f"<title>Veille Code du travail</title><link>{html.escape(base or '.')}</link>"
        "<description>Nouveaux textes et modifications du Code du travail</description>"
        + "".join(entries) + "</channel></rss>",
        encoding="utf-8",
    )
