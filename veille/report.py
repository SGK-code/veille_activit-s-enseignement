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
MOIS_COURT = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]

# ---------------------------------------------------------------- styles
# Couleurs en jetons : le site utilise des variables CSS (avec mode sombre), l'email reçoit les
# valeurs claires en dur (Gmail et Outlook ignorent les variables CSS).
LIGHT = {
    "fg": "#1a1f2b", "muted": "#5d6576", "bg": "#f4f5f8", "surface": "#ffffff", "surface2": "#f7f8fb",
    "line": "#e2e5ec", "accent": "#2348c9", "accent-soft": "#e9eefc", "chip": "#eef0f4",
    "mod": "#2b67d6", "cre": "#1d8a50", "abr": "#c4372c", "jo": "#7a4fd0",
    "del": "#fde4e1", "ins": "#dcf3e3", "soon": "#fff5dd", "soon-line": "#e0a100", "soon-fg": "#7a5300",
}
DARK = {
    "fg": "#e7e9ee", "muted": "#9aa1ae", "bg": "#101217", "surface": "#191c23", "surface2": "#1f232b",
    "line": "#2a2e38", "accent": "#86a6ff", "accent-soft": "#1f2944", "chip": "#262a33",
    "mod": "#76a2f2", "cre": "#55c48a", "abr": "#f0756a", "jo": "#b393f5",
    "del": "#4a2523", "ins": "#1c3d29", "soon": "#3a2f15", "soon-line": "#d9a52a", "soon-fg": "#f0cc7a",
}

CSS = """
*{box-sizing:border-box}
body{margin:0;font:16px/1.6 "Segoe UI",system-ui,-apple-system,Roboto,"Helvetica Neue",sans-serif;color:var(--fg);
background:var(--bg);-webkit-font-smoothing:antialiased}
.wrap{max-width:920px;margin:0 auto;padding:0 18px 64px}
a{color:var(--accent)}
.topbar{background:var(--surface);border-bottom:1px solid var(--line);position:sticky;top:0;z-index:5}
.topbar .in{max-width:920px;margin:0 auto;padding:10px 18px;display:flex;gap:14px;align-items:center;flex-wrap:wrap}
.brand{font-weight:700;color:var(--fg);text-decoration:none;display:flex;align-items:center;gap:10px}
.brand .mk{width:28px;height:28px;border-radius:8px;background:var(--accent);color:var(--surface);display:inline-block;
text-align:center;line-height:28px;font-size:.78rem;font-weight:800;letter-spacing:.02em}
.topbar nav{display:flex;gap:2px;margin-left:auto;flex-wrap:wrap}
.topbar nav a{color:var(--muted);text-decoration:none;padding:6px 11px;border-radius:8px;font-size:.92rem}
.topbar nav a:hover,.topbar nav a.on{background:var(--accent-soft);color:var(--accent)}
.hero{padding:34px 0 6px}
.eyebrow{text-transform:uppercase;letter-spacing:.09em;font-size:.74rem;color:var(--accent);font-weight:700;margin:0 0 4px}
h1{font-size:1.95rem;line-height:1.2;margin:0 0 6px;letter-spacing:-.015em}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:22px 0 4px}
.stat{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:14px 16px}
.stat b{display:block;font-size:1.75rem;line-height:1.15;font-variant-numeric:tabular-nums}
.stat b.sm{font-size:1.1rem;line-height:1.6}
.stat span{color:var(--muted);font-size:.85rem}
.stat.hot{background:var(--soon);border-color:var(--soon-line)}.stat.hot span{color:var(--soon-fg)}
h2{font-size:1.15rem;margin:2.4rem 0 .8rem;display:flex;align-items:center;gap:10px;flex-wrap:wrap}
h2 .count{font-size:.76rem;font-weight:700;background:var(--accent-soft);color:var(--accent);border-radius:99px;padding:1px 9px}
h2 .more{margin-left:auto;font-size:.88rem;font-weight:500}
h3{font-size:1.03rem;margin:0 0 .4rem;line-height:1.35}
h3 a{text-decoration:none}h3 a:hover{text-decoration:underline}
.muted{color:var(--muted);font-size:.9rem}
.lead{color:var(--muted);margin:0}
.card{background:var(--surface);border:1px solid var(--line);border-left:4px solid var(--line);border-radius:12px;
padding:16px 18px;margin:12px 0}
.card p:last-child{margin-bottom:0}
.card.digest{border-left-color:var(--accent)}
.card.k-mod{border-left-color:var(--mod)}.card.k-cre{border-left-color:var(--cre)}
.card.k-abr{border-left-color:var(--abr)}.card.k-jo{border-left-color:var(--jo)}
.card.soon{background:var(--soon);border-left-color:var(--soon-line)}
.tags{margin:2px 0 4px}
.tag{display:inline-block;font-size:.74rem;font-weight:600;padding:2px 9px;border-radius:99px;background:var(--chip);
color:var(--muted);margin:0 6px 6px 0;white-space:nowrap}
.tag.date{background:var(--accent-soft);color:var(--accent)}
.tag.k-mod{color:var(--mod)}.tag.k-cre{color:var(--cre)}.tag.k-abr{color:var(--abr)}.tag.k-jo{color:var(--jo)}
.tag.pop{background:var(--ins);color:var(--cre)}
.tag.imp-Fort{background:var(--del);color:var(--abr)}.tag.imp-Moyen{background:var(--soon);color:var(--soon-fg)}
.tag.urgent{background:var(--soon);color:var(--soon-fg)}
.soon .tag:not(.date){background:var(--surface)}.soon .tag.urgent{background:var(--soon-line);color:#fff}
details{margin-top:10px}
summary{cursor:pointer;color:var(--accent);font-size:.9rem;font-weight:600}
.diff{font-size:.9rem;line-height:1.65;background:var(--surface2);border:1px solid var(--line);padding:12px 14px;
border-radius:10px;margin-top:8px}
del{background:var(--del);text-decoration:line-through;border-radius:3px}
ins{background:var(--ins);text-decoration:none;border-radius:3px}
ul.ecartes{font-size:.88rem;color:var(--muted);padding-left:18px}ul.ecartes li{margin:3px 0}
.warn{font-size:.84rem;color:var(--muted);border-top:1px solid var(--line);padding-top:16px;margin-top:3rem}
.nav a{margin-right:14px}
.list{list-style:none;padding:0;margin:0}
.list li a{display:flex;gap:14px;align-items:center;background:var(--surface);border:1px solid var(--line);
border-radius:12px;padding:12px 16px;margin:8px 0;text-decoration:none;color:var(--fg)}
.list li a:hover{border-color:var(--accent)}
.list .t{font-weight:600}.list .s{color:var(--muted);font-size:.86rem;margin-left:auto;text-align:right}
.ev{display:grid;grid-template-columns:64px 1fr;gap:16px;background:var(--surface);border:1px solid var(--line);
border-left:4px solid var(--line);border-radius:12px;padding:14px 16px;margin:10px 0}
.ev.k-mod{border-left-color:var(--mod)}.ev.k-cre{border-left-color:var(--cre)}.ev.k-abr{border-left-color:var(--abr)}
.ev.soon{background:var(--soon);border-left-color:var(--soon-line)}
.ev .d{text-align:center;border-radius:10px;background:var(--accent-soft);color:var(--accent);padding:8px 0;align-self:start}
.ev .d b{display:block;font-size:1.45rem;line-height:1.1}
.ev .d small{display:block;font-size:.7rem;font-weight:700;text-transform:uppercase;letter-spacing:.04em}
.ev h3{margin-bottom:.25rem}.ev .muted{margin:.2rem 0 0}
.tools{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:20px 0 4px}
.tools button{font:inherit;font-size:.88rem;border:1px solid var(--line);background:var(--surface);color:var(--fg);
padding:6px 13px;border-radius:99px;cursor:pointer}
.tools button.on{background:var(--accent);border-color:var(--accent);color:var(--surface)}
.tools input{font:inherit;font-size:.92rem;flex:1;min-width:180px;border:1px solid var(--line);background:var(--surface);
color:var(--fg);padding:7px 13px;border-radius:99px}
.empty{color:var(--muted);text-align:center;padding:30px 0}
.grid3{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:12px}
.grid3 .card{margin:0}
.tile{display:block;background:var(--surface);border:1px solid var(--line);border-top:4px solid var(--accent);
border-radius:12px;padding:16px 18px;text-decoration:none;color:var(--fg)}
.tile:hover{border-color:var(--accent)}.tile b{display:block;font-size:1.1rem}.tile span{color:var(--muted);font-size:.88rem}
.tile.cy1{border-top-color:var(--cre)}.tile.cy2{border-top-color:var(--mod)}.tile.cy3{border-top-color:var(--jo)}
.card.cy1{border-left-color:var(--cre)}.card.cy2{border-left-color:var(--mod)}.card.cy3{border-left-color:var(--jo)}
.tag.cy1{background:var(--ins);color:var(--cre)}.tag.cy2{background:var(--accent-soft);color:var(--mod)}
.tag.cy3{color:var(--jo)}
.tag.st-en-vigueur{background:var(--ins);color:var(--cre)}.tag.st-bientot{background:var(--soon);color:var(--soon-fg)}
.tag.st-a-venir{background:var(--accent-soft);color:var(--accent)}.tag.st-abroge{background:var(--chip);color:var(--muted)}
.card.st-en-vigueur{border-left-color:var(--cre)}.card.st-bientot{border-left-color:var(--soon-line)}
.card.st-a-venir{border-left-color:var(--accent)}.card.st-abroge{border-left-color:var(--line)}
h3.dom{font-size:.8rem;text-transform:uppercase;letter-spacing:.07em;color:var(--muted);margin:1.6rem 0 .2rem}
.comp{margin:.1rem 0 0}
.fiche h4,.prog h4{font-size:.76rem;text-transform:uppercase;letter-spacing:.07em;color:var(--muted);margin:1.1rem 0 .3rem}
.fiche ol,.fiche ul,.prog ul{padding-left:22px;margin:.2rem 0}.fiche li,.prog li{margin:.3rem 0}
.fiche p{margin:.2rem 0}
.tip{background:var(--soon);border-radius:10px;padding:10px 14px;margin-top:14px;font-size:.93rem}
.tip b{color:var(--soon-fg)}
.check{list-style:none;padding:0;margin:0}.check li{padding:9px 0 9px 32px;position:relative;border-bottom:1px solid var(--line)}
.check li:last-child{border-bottom:0}
.check li:before{content:"";position:absolute;left:4px;top:13px;width:14px;height:14px;border:2px solid var(--accent);
border-radius:4px}
.tools select{font:inherit;font-size:.9rem;border:1px solid var(--line);background:var(--surface);color:var(--fg);
padding:6px 12px;border-radius:99px;max-width:100%}
.btn{display:inline-block;font:inherit;font-size:.9rem;font-weight:600;border:1px solid var(--accent);background:var(--accent);
color:var(--surface);padding:7px 16px;border-radius:99px;cursor:pointer;text-decoration:none;margin-top:8px}
.btn.ghost{background:transparent;color:var(--accent)}
.phase{font-size:.9rem;margin:.15rem 0}
.list.plain li{display:flex;gap:14px;align-items:center;background:var(--surface);border:1px solid var(--line);
border-radius:12px;padding:10px 16px;margin:6px 0}
.tools label{display:inline-flex;gap:6px;align-items:center;cursor:pointer}
.tools input[type=checkbox]{flex:none;min-width:0;width:16px;height:16px;padding:0;margin:0;accent-color:var(--accent)}
.card.web{border-left-color:var(--jo)}.card.web h3 a{overflow-wrap:anywhere}
.back{margin:18px 0 0;font-size:.92rem}
table.mc{width:100%;border-collapse:collapse;font-size:.93rem;background:var(--surface);border:1px solid var(--line);
border-radius:12px;overflow:hidden;margin-top:10px}
table.mc th,table.mc td{border-bottom:1px solid var(--line);padding:9px 12px;text-align:left;vertical-align:top}
table.mc th{width:30%;font-weight:600}table.mc tr:last-child th,table.mc tr:last-child td{border-bottom:0}
@media (max-width:560px){h1{font-size:1.5rem}.hero{padding-top:24px}.ev{grid-template-columns:52px 1fr;gap:12px}
.list .s{display:none}.topbar nav{margin-left:0}table.mc th{width:40%}}
@media print{.noprint,.tools,.topbar{display:none!important}body{background:#fff;color:#000;font-size:12pt}
.card{border:1px solid #bbb;break-inside:avoid}.wrap{max-width:none;padding:0}.warn{margin-top:1.5rem}
details{display:block}details>summary{display:none}a{color:#000;text-decoration:none}}
"""


def _vars(tokens: dict) -> str:
    return ";".join(f"--{k}:{v}" for k, v in tokens.items())


def _css(email: bool = False) -> str:
    if email:  # valeurs claires en dur, pas de mode sombre
        css = CSS
        for k in sorted(LIGHT, key=len, reverse=True):
            css = css.replace(f"var(--{k})", LIGHT[k])
        return css.replace("position:sticky", "position:static")
    return (f":root{{{_vars(LIGHT)};color-scheme:light dark}}"
            f"@media (prefers-color-scheme:dark){{:root{{{_vars(DARK)}}}}}" + CSS)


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


def _clean_digest(text: str) -> str:
    """Retire le titre « À retenir » que l'IA ajoute parfois (il est déjà affiché)."""
    return re.sub(r"^\s*(#+\s*|\*\*)?À retenir\W*\n", "", text, flags=re.I)


ACTION = {"modifié": "modification", "créé": "création", "abrogé": "abrogation"}
KIND_CLS = {"modifié": "k-mod", "créé": "k-cre", "abrogé": "k-abr"}


# ---------------------------------------------------------------- Markdown
def build_markdown(run_date: str, digest: str | None, jorf_items: list[dict], changes: list[dict],
                   upcoming: list[dict] = (), reminders: list[dict] = (), jorf_out=(), changes_out=()) -> str:
    lines = [f"# Veille Code du travail — {run_date}", ""]
    if digest:
        lines += ["## À retenir", "", _clean_digest(digest), ""]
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


def _md_badges(item: dict) -> str:
    bits = list(item.get("tags") or [])
    if item.get("impact"):
        bits.append(f"impact {item['impact'].lower()}")
    return f"`{' · '.join(bits)}`" if bits else ""


# ---------------------------------------------------------------- briques HTML
esc = html.escape


def _tag(text: str | None, cls: str = "") -> str:
    return f"<span class='tag {cls}'>{esc(text)}</span>" if text else ""


def _badges(item: dict) -> str:
    out = "".join(_tag(t, "pop") for t in (item.get("tags") or []))
    if item.get("impact"):
        out += _tag(f"Impact {item['impact'].lower()}", f"imp-{item['impact']}")
    return out


def _countdown(n: int | None) -> str | None:
    if n is None:
        return None
    if n <= 0:
        return "aujourd'hui"
    if n <= 60:
        return f"J-{n}"
    mois = round(n / 30.44)
    return f"dans {mois} mois" if mois < 24 else f"dans {round(n / 365.25)} ans"


def _within(rows: list[dict], today: str, days: int) -> int:
    return sum(1 for r in rows if (n := days_until(r.get("date_effet"), today)) is not None and n <= days)


def _section(title: str, n: int | None = None, more: str = "") -> str:
    count = f"<span class='count'>{n}</span>" if n is not None else ""
    return f"<h2>{esc(title)}{count}{more}</h2>"


def _stats(items: list[tuple]) -> str:
    """items : (valeur, libellé[, classe])"""
    cells = []
    for v, label, *cls in items:
        small = " class='sm'" if isinstance(v, str) and len(v) > 6 else ""
        cells.append(f"<div class='stat {cls[0] if cls else ''}'><b{small}>{esc(str(v))}</b>"
                     f"<span>{esc(label)}</span></div>")
    return f"<div class='stats'>{''.join(cells)}</div>"


NAV = [("index.html", "Accueil", "home"), ("activites.html", "Activités", "act"),
       ("sur-le-web.html", "Sur le web", "web"), ("programmes.html", "Programmes", "prog"), ("circulaires.html", "Circulaires", "circ"),
       ("veille.html", "Veille travail", "veille")]
_TOPBAR_RE = re.compile(r"<header class='topbar[^']*'>.*?</header>", re.S)


def _topbar(prefix: str, active: str) -> str:
    active = "veille" if active in ("report", "cal", "rss") else active
    nav = "".join(f"<a href='{prefix}{h}'{' class=on' if k == active else ''}>{t}</a>" for h, t, k in NAV)
    return (f"<header class='topbar noprint'><div class='in'><a class='brand' href='{prefix}index.html'>"
            f"<span class='mk'>CM</span>Classe clé en main</a><nav>{nav}</nav></div></header>")


def _html_ecartes(jorf_out, changes_out) -> str:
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
    return (_section("Écartés", len(jorf_out) + len(changes_out))
            + "<div class='card'><p class='muted' style='margin-top:0'>Non détaillés car hors de ton périmètre "
              "(réglable dans perimetre.toml). Garde un œil dessus les premières semaines.</p>"
            + "".join(parts) + "</div>")


def _diff_block(ch: dict) -> str:
    if ch["kind"] == "modifié" and (ch.get("old_text") or ch.get("new_text")):
        return (f"<details><summary>Voir le texte avant / après</summary>"
                f"<div class='diff'>{word_diff_html(ch.get('old_text') or '', ch.get('new_text') or '')}</div></details>")
    if ch["kind"] == "créé" and ch.get("new_text"):
        return f"<details><summary>Voir le texte</summary><div class='diff'><ins>{esc(ch['new_text'])}</ins></div></details>"
    if ch["kind"] == "abrogé" and ch.get("old_text"):
        return f"<details><summary>Voir le texte abrogé</summary><div class='diff'><del>{esc(ch['old_text'])}</del></div></details>"
    return ""


def _art_link(num: str, url: str | None) -> str:
    return f"<a href='{url}'>Article {esc(num)}</a>" if url else f"Article {esc(num)}"


def _meta(item: dict) -> str:
    bits = [x for x in (item.get("path"), item.get("source") and f"Source : {item['source']}") if x]
    return f"<p class='muted'>{' · '.join(esc(x) for x in bits)}</p>" if bits else ""


def _change_card(ch: dict, today: str, upcoming: bool = False) -> str:
    kcls = KIND_CLS.get(ch["kind"], "")
    url = article_url(ch.get("new_id") or ch.get("old_id"))
    if upcoming:
        n = days_until(ch.get("date_effet"), today)
        tags = (_tag(ACTION[ch["kind"]], kcls) + _tag(f"s'applique le {fr_date(ch.get('date_effet'))}", "date")
                + _tag(_countdown(n)))
    else:
        tags = (_tag(ch["kind"], kcls) + _tag(ch.get("date_debut") and f"en vigueur le {fr_date(ch['date_debut'])}", "date")
                + _tag(ch.get("announced") and f"annoncé le {fr_date(ch['announced'])}"))
    return (f"<div class='card {kcls}'><h3>{_art_link(ch['num'], url)}</h3><div class='tags'>{tags}{_badges(ch)}</div>"
            f"{_meta(ch)}{_md(ch.get('summary') or NO_SUMMARY)}{_diff_block(ch)}</div>")


def _reminder_card(r: dict, today: str) -> str:
    n = days_until(r.get("date_effet"), today)
    url = article_url(r.get("future_id") or r.get("current_id"))
    tags = (_tag(ACTION.get(r["kind"], r["kind"]), KIND_CLS.get(r["kind"], ""))
            + _tag(f"le {fr_date(r.get('date_effet'))}", "date") + _tag(f"J-{n}", "urgent")
            + _tag(r.get("first_seen") and f"annoncé le {fr_date(r['first_seen'])}"))
    return (f"<div class='card soon'><h3>{_art_link(r['num'], url)}</h3><div class='tags'>{tags}</div>"
            f"{_meta(r)}{_md(r.get('summary') or NO_SUMMARY)}</div>")


def _jorf_card(it: dict) -> str:
    tags = _tag(it.get("nature"), "k-jo") + _tag(it.get("date") and f"publié le {fr_date(it['date'])}", "date")
    return (f"<div class='card k-jo'><h3><a href='{jorf_url(it['cid'])}'>{esc(it['title'])}</a></h3>"
            f"<div class='tags'>{tags}{_badges(it)}</div>{_md(it.get('summary') or NO_SUMMARY)}</div>")


def _page(title: str, body: str, email: bool = False, top: str = "") -> str:
    return (f"<!DOCTYPE html><html lang='fr'><head><meta charset='utf-8'>"
            f"<meta name='viewport' content='width=device-width,initial-scale=1'><title>{esc(title)}</title>"
            f"<style>{_css(email)}</style></head><body>{top}<main class='wrap'>{body}</main></body></html>")


# ---------------------------------------------------------------- rapport
def build_html(run_date: str, digest: str | None, jorf_items: list[dict], changes: list[dict],
               site_url: str | None = None, upcoming: list[dict] = (), reminders: list[dict] = (),
               jorf_out=(), changes_out=(), for_site: bool = False) -> str:
    """for_site=False : version email (styles en dur, liens absolus vers le site si SITE_URL).
    for_site=True : page du site local, avec barre de navigation relative."""
    try:
        weekday = JOURS[date.fromisoformat(run_date).weekday()].capitalize() + " "
    except ValueError:
        weekday = ""
    body = [f"<div class='hero'><p class='eyebrow'>Rapport de veille</p><h1>{weekday}{esc(fr_date(run_date))}</h1>"
            f"<p class='lead'>Ce qui a bougé dans le Code du travail et au Journal officiel depuis la dernière veille.</p>"]
    stats = [(len(jorf_items), "texte(s) au JO"), (len(changes), "article(s) modifié(s)"),
             (len(upcoming), "changement(s) à venir annoncé(s)")]
    if reminders:
        stats.append((len(reminders), "rappel(s) : s'applique bientôt", "hot"))
    body.append(_stats(stats) + "</div>")
    if digest:
        digest = _clean_digest(digest)
        body.append(_section("À retenir") + f"<div class='card digest'>{_md(digest)}</div>")
    if reminders:
        body.append(_section("Rappels : s'applique bientôt", len(reminders)))
        body += [_reminder_card(r, run_date) for r in reminders]
    if jorf_items:
        body.append(_section("Nouveaux textes au Journal officiel", len(jorf_items)))
        body += [_jorf_card(it) for it in jorf_items]
    if upcoming:
        body.append(_section("Changements à venir, nouvellement annoncés", len(upcoming))
                    + "<p class='muted'>Publiés au Journal officiel mais pas encore applicables.</p>")
        body += [_change_card(ch, run_date, upcoming=True) for ch in upcoming]
    if changes:
        body.append(_section("Articles du Code du travail modifiés depuis la dernière veille", len(changes)))
        body += [_change_card(ch, run_date) for ch in changes]
    body.append(_html_ecartes(jorf_out, changes_out))
    if site_url and not for_site:
        body.append(f"<p class='muted nav'><a href='{site_url}/veille.html'>Tous les rapports</a>"
                    f"<a href='{site_url}/a-venir.html'>Calendrier des échéances</a></p>")
    body.append(f"<p class='warn'>{esc(DISCLAIMER)}</p>")
    top = _topbar("../", "report") if for_site else ""
    return _page(f"Veille Code du travail — {run_date}", "\n".join(body), email=not for_site, top=top)


# ---------------------------------------------------------------- calendrier
CAL_JS = """
<script>
(function(){
  var kind='all', q='';
  var evs=[].slice.call(document.querySelectorAll('.ev')), months=[].slice.call(document.querySelectorAll('.month'));
  var empty=document.getElementById('empty');
  function apply(){
    var shown=0;
    evs.forEach(function(e){
      var ok=(kind==='all'||e.dataset.kind===kind)&&(!q||e.dataset.q.indexOf(q)>=0);
      e.style.display=ok?'':'none'; if(ok) shown++;
    });
    months.forEach(function(m){ m.style.display=m.querySelector('.ev:not([style*="none"])')?'':'none'; });
    if(empty) empty.style.display=shown?'none':'';
  }
  document.querySelectorAll('.tools button').forEach(function(b){
    b.addEventListener('click',function(){
      document.querySelectorAll('.tools button').forEach(function(x){x.classList.remove('on');});
      b.classList.add('on'); kind=b.dataset.kind; apply();
    });
  });
  var s=document.getElementById('q');
  if(s) s.addEventListener('input',function(){ q=s.value.trim().toLowerCase(); apply(); });
})();
</script>
"""


def _event(r: dict, today: str, with_summary: bool = True) -> str:
    d = r.get("date_effet")
    n = days_until(d, today)
    soon = n is not None and n <= 30
    kcls = KIND_CLS.get(r["kind"], "")
    url = article_url(r.get("future_id") or r.get("current_id"))
    try:
        dd = date.fromisoformat(d[:10])
        box = f"<b>{dd.day}</b><small>{MOIS_COURT[dd.month - 1]}</small><small>{dd.year}</small>"
    except (TypeError, ValueError):
        box = "<b>?</b><small>date</small>"
    tags = (_tag(ACTION.get(r["kind"], r["kind"]), kcls) + _tag(fr_date(d), "date")
            + _tag(_countdown(n), "urgent" if soon else ""))
    summary = (f"<details><summary>Synthèse</summary>{_md(r['summary'])}</details>"
               if with_summary and r.get("summary") else "")
    q = " ".join(x for x in (r.get("num"), r.get("path"), r.get("source"), r.get("summary")) if x).lower()
    return (f"<div class='ev {kcls}{' soon' if soon else ''}' data-kind='{kcls}' data-q='{esc(q, quote=True)}'>"
            f"<div class='d'>{box}</div><div><h3>{_art_link(r['num'], url)}</h3><div class='tags'>{tags}</div>"
            f"{_meta(r)}{summary}</div></div>")


def write_calendar(docs_dir: Path, rows: list[dict], today: str, horizon_days: int) -> None:
    docs_dir.mkdir(parents=True, exist_ok=True)
    soon, year = _within(rows, today, 30), _within(rows, today, 365)
    per_month: dict[str, int] = {}
    for r in rows:
        k = (r.get("date_effet") or "?")[:7]
        per_month[k] = per_month.get(k, 0) + 1
    body = [f"<div class='hero'><p class='eyebrow'>Calendrier</p><h1>Échéances à venir</h1>"
            f"<p class='lead'>Changements du Code du travail déjà publiés mais pas encore applicables "
            f"(horizon : {horizon_days // 365} ans) · {len(rows)} échéance(s) · mis à jour le {fr_date(today)}</p>",
            _stats([(len(rows), "échéance(s) au total"), (soon, "dans les 30 jours", "hot" if soon else ""),
                    (year, "dans les 12 mois"),
                    (fr_date(rows[0].get("date_effet")) if rows else "—", "prochaine échéance")]) + "</div>"]
    if not rows:
        body.append("<p class='empty'>Aucun changement à venir détecté pour l'instant.</p>")
    else:
        kinds = [("all", "Tout")] + [(KIND_CLS[k], ACTION[k].capitalize()) for k in ACTION
                                     if any(r["kind"] == k for r in rows)]
        body.append("<div class='tools'>" + "".join(
            f"<button data-kind='{k}'{' class=on' if k == 'all' else ''}>{t}</button>" for k, t in kinds)
            + "<input id='q' type='search' placeholder='Rechercher un article, une loi…' aria-label='Rechercher'></div>")
        month, open_section = None, False
        for r in rows:
            d = r.get("date_effet")
            m = d[:7] if d else "?"
            if m != month:
                if open_section:
                    body.append("</section>")
                month, open_section = m, True
                label = f"{MOIS[int(m[5:7]) - 1].capitalize()} {m[:4]}" if d else "Date non précisée"
                body.append(f"<section class='month'>{_section(label, per_month.get(m, 0))}")
            body.append(_event(r, today))
        body.append("</section><p id='empty' class='empty' style='display:none'>Aucune échéance ne correspond.</p>")
    body.append(f"<p class='warn'>{esc(DISCLAIMER)}</p>")
    page = _page("Calendrier des échéances — Code du travail", "\n".join(body) + (CAL_JS if rows else ""),
                 top=_topbar("", "cal"))
    (docs_dir / "a-venir.html").write_text(page, encoding="utf-8")


# ---------------------------------------------------------------- site + RSS
_COUNT_RE = {
    "jo": re.compile(r"^## Nouveaux textes au Journal officiel \((\d+)\)", re.M),
    "art": re.compile(r"^## Articles du Code du travail modifiés[^(]*\((\d+)\)", re.M),
    "up": re.compile(r"^## Changements à venir[^(]*\((\d+)\)", re.M),
    "rap": re.compile(r"^## Rappels[^(]*\((\d+)\)", re.M),
}


def _report_counts(md_path: Path) -> str:
    try:
        text = md_path.read_text(encoding="utf-8")
    except OSError:
        return ""
    c = {k: int(m.group(1)) if (m := rx.search(text)) else 0 for k, rx in _COUNT_RE.items()}
    bits = [f"{c['jo']} JO", f"{c['art']} article(s)"]
    if c["up"]:
        bits.append(f"{c['up']} à venir")
    if c["rap"]:
        bits.append(f"{c['rap']} rappel(s)")
    return " · ".join(bits)


_STYLE_RE = re.compile(r"<style>.*?</style>", re.S)


def _restyle(path: Path) -> None:
    """Applique le style actuel aux anciens rapports du site (le contenu ne change pas)."""
    text = path.read_text(encoding="utf-8")
    new = _STYLE_RE.sub(lambda _: f"<style>{_css()}</style>", text, count=1)
    if "<header class='topbar" in new:  # barre de navigation mise à jour (nouveaux menus)
        new = _TOPBAR_RE.sub(lambda _: _topbar("../", "report"), new, count=1)
    else:
        new = new.replace("<body>", "<body>" + _topbar("../", "report") + "<main class='wrap'>", 1)
        new = new.replace("</body>", "</main></body>", 1)
    if new != text:
        path.write_text(new, encoding="utf-8")


def write_site(docs_dir: Path, site_url: str | None, upcoming_rows: list[dict] | None = None,
               today: str | None = None) -> None:
    docs_dir.mkdir(parents=True, exist_ok=True)
    today = today or date.today().isoformat()
    reports = sorted((docs_dir / "rapports").glob("*.html"), reverse=True)
    for p in reports:
        _restyle(p)
    md_dir = docs_dir.parent / "reports"

    rows = upcoming_rows or []
    soon = _within(rows, today, 30)
    body = [f"<div class='hero'><p class='eyebrow'>Veille juridique</p><h1>Code du travail</h1>"
            f"<p class='lead'>Modifications, nouveaux textes au Journal officiel et échéances à venir. "
            f"Mis à jour le {fr_date(today)}.</p>",
            _stats([(len(reports), "rapport(s)"), (len(rows), "échéance(s) à venir"),
                    (soon, "dans les 30 jours", "hot" if soon else ""),
                    (fr_date(rows[0].get("date_effet")) if rows else "—", "prochaine échéance")]) + "</div>"]
    if rows:
        body.append(_section("Prochaines échéances", None, "<a class='more' href='a-venir.html'>Tout le calendrier →</a>"))
        body += [_event(r, today, with_summary=False) for r in rows[:5]]
    body.append(_section("Rapports", len(reports)))
    if reports:
        items = []
        for p in reports:
            try:
                d = date.fromisoformat(p.stem)
                label = f"{JOURS[d.weekday()].capitalize()} {fr_date(p.stem)}"
            except ValueError:
                label = p.stem
            items.append(f"<li><a href='rapports/{p.name}'><span class='t'>{esc(label)}</span>"
                         f"<span class='s'>{esc(_report_counts(md_dir / (p.stem + '.md')))}</span></a></li>")
        body.append(f"<ul class='list'>{''.join(items)}</ul>")
    else:
        body.append("<p class='empty'>Aucun rapport pour l'instant.</p>")
    body.append(f"<p class='warn'>{esc(DISCLAIMER)}</p>")
    (docs_dir / "veille.html").write_text(_page("Veille Code du travail", "\n".join(body), top=_topbar("", "veille")),
                                          encoding="utf-8")
    # l'accueil du site est l'espace enseignant (activités, programmes, circulaires) : on le régénère aussi,
    # ce qui recalcule le statut des textes (en vigueur / bientôt obsolète / à venir) à la date du jour
    from ecole.site import build as build_ecole

    build_ecole(docs_dir, today)

    base = site_url or ""
    entries = []
    for p in reports[:30]:
        d = datetime.strptime(p.stem, "%Y-%m-%d")
        link = f"{base}/rapports/{p.name}" if base else f"rapports/{p.name}"
        entries.append(
            f"<item><title>Veille Code du travail — {p.stem}</title><link>{esc(link)}</link>"
            f"<guid isPermaLink='false'>veille-{p.stem}</guid><pubDate>{format_datetime(d)}</pubDate></item>"
        )
    (docs_dir / "feed.xml").write_text(
        "<?xml version='1.0' encoding='UTF-8'?><rss version='2.0'><channel>"
        f"<title>Veille Code du travail</title><link>{esc(base or '.')}</link>"
        "<description>Nouveaux textes et modifications du Code du travail</description>"
        + "".join(entries) + "</channel></rss>",
        encoding="utf-8",
    )
