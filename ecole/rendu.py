"""Mise en page commune du site : couleurs (mode clair et sombre), styles et petites briques HTML."""
from __future__ import annotations

import html
import re
from datetime import date

import markdown as md

MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre"]
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]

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
.brand .mk{min-width:28px;height:28px;padding:0 6px;border-radius:8px;background:var(--accent);color:var(--surface);
display:inline-block;text-align:center;line-height:28px;font-size:.72rem;font-weight:800;letter-spacing:.03em}
.skip{position:absolute;left:-9999px;top:8px;z-index:10;background:var(--accent);color:var(--surface);padding:8px 14px;
border-radius:8px;font-weight:600}
.skip:focus{left:8px}
.sr-only{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap;
border:0}
:focus-visible{outline:3px solid var(--accent);outline-offset:2px}
main:focus{outline:none}
abbr[title]{text-decoration:underline dotted;text-underline-offset:2px;cursor:help}
.lexique{margin-top:2rem;background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:12px 16px}
.lexique dl{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:6px 18px;margin:12px 0 0}
.lexique dl div{display:flex;gap:10px}.lexique dt{font-weight:700;min-width:58px}.lexique dd{margin:0;color:var(--muted);
font-size:.92rem}
.variants{margin:.4rem 0 0;font-size:.9rem}.variants a{margin-right:4px}
.plus{display:block;margin:18px auto 0}
.etapes{list-style:none;padding:0;margin:.6rem 0}.etapes li{margin:.25rem 0}
.niv-etat{margin:.2rem 0 .4rem}
.mc-pane h3{font-size:.95rem;margin:14px 0 0}
.tile.cy0{border-top-color:var(--line)}
.autres{font-size:.9rem;margin:.3rem 0 0}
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
.warn{font-size:.84rem;color:var(--muted);border-top:1px solid var(--line);padding-top:16px;margin-top:3rem}
.list{list-style:none;padding:0;margin:0}
.list li a{display:flex;gap:14px;align-items:center;background:var(--surface);border:1px solid var(--line);
border-radius:12px;padding:12px 16px;margin:8px 0;text-decoration:none;color:var(--fg)}
.list li a:hover{border-color:var(--accent)}
.list .t{font-weight:600}.list .s{color:var(--muted);font-size:.86rem;margin-left:auto;text-align:right}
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
@media (max-width:560px){h1{font-size:1.5rem}.hero{padding-top:24px}.list .s{display:none}.topbar nav{margin-left:0}table.mc th{width:40%}}
@media print{.noprint,.tools,.topbar{display:none!important}body{background:#fff;color:#000;font-size:12pt}
.card{border:1px solid #bbb;break-inside:avoid}.wrap{max-width:none;padding:0}.warn{margin-top:1.5rem}
details{display:block}details>summary{display:none}a{color:#000;text-decoration:none}}
"""


def _vars(tokens: dict) -> str:
    return ";".join(f"--{k}:{v}" for k, v in tokens.items())


def css() -> str:
    return (f":root{{{_vars(LIGHT)};color-scheme:light dark}}"
            f"@media (prefers-color-scheme:dark){{:root{{{_vars(DARK)}}}}}" + CSS)


esc = html.escape


def md_html(text: str | None) -> str:
    return md.markdown(text or "", extensions=["extra", "sane_lists"])


def fr_date(iso: str | None) -> str:
    if not iso:
        return "date non précisée"
    try:
        d = date.fromisoformat(str(iso)[:10])
    except ValueError:
        return str(iso)
    return f"{d.day}{'er' if d.day == 1 else ''} {MOIS[d.month - 1]} {d.year}"


def days_until(iso: str | None, today: str) -> int | None:
    try:
        return (date.fromisoformat(str(iso)[:10]) - date.fromisoformat(today)).days
    except (TypeError, ValueError):
        return None


def tag(text: str | None, cls: str = "") -> str:
    return f"<span class='tag {cls}'>{esc(text)}</span>" if text else ""


def section(title: str, n: int | None = None, more: str = "") -> str:
    count = f"<span class='count'>{n}</span>" if n is not None else ""
    return f"<h2>{esc(title)}{count}{more}</h2>"


def stats(items: list[tuple]) -> str:
    """items : (valeur, libellé[, classe])"""
    cells = []
    for v, label, *cls in items:
        small = " class='sm'" if isinstance(v, str) and len(v) > 6 else ""
        cells.append(f"<div class='stat {cls[0] if cls else ''}'><b{small}>{esc(str(v))}</b>"
                     f"<span>{esc(label)}</span></div>")
    return f"<div class='stats'>{''.join(cells)}</div>"


NAV = [("index.html", "Accueil", "home"), ("activites.html", "Activités", "act"),
       ("programmes.html", "Programmes", "prog"), ("circulaires.html", "Circulaires", "circ")]
SITE_URL = "https://sgk-code.github.io/veille_activit-s-enseignement/"
SITE_NOM = "Classe clé en main"
DESCRIPTION = ("Pour les enseignants remplaçants du premier degré (Haut-Rhin) : activités publiées par des enseignants, "
               "classées par cycle, programmes en vigueur et circulaires à connaître, mis à jour chaque semaine.")


def topbar(prefix: str, active: str) -> str:
    nav = "".join(f"<a href='{prefix}{h}'{' class=on aria-current=page' if k == active else ''}>{t}</a>"
                  for h, t, k in NAV)
    return (f"<header class='topbar noprint'><div class='in'><a class='brand' href='{prefix}index.html'>"
            f"<span class='mk' aria-hidden='true'>CCM</span>{SITE_NOM}</a>"
            f"<nav aria-label='Navigation principale'>{nav}</nav></div></header>")


def lien_ext(url: str, label: str, cls: str = "") -> str:
    """Lien vers un autre site, ouvert dans un nouvel onglet (annoncé aux lecteurs d'écran)."""
    c = f" class='{cls}'" if cls else ""
    return (f"<a{c} href='{esc(url, quote=True)}' rel='noopener' target='_blank'>{esc(label)} "
            f"<span aria-hidden='true'>↗</span><span class='sr-only'> (nouvel onglet)</span></a>")


# --------------------------------------------------------------------------- sigles
SIGLES = {
    "AESH": "accompagnant ou accompagnante des élèves en situation de handicap",
    "APC": "activités pédagogiques complémentaires",
    "APS": "activités physiques et sportives",
    "ASH": "adaptation scolaire et scolarisation des élèves handicapés",
    "ASSN": "attestation du savoir nager en sécurité",
    "BO": "Bulletin officiel de l'Éducation nationale",
    "Dasen": "directeur ou directrice académique des services de l'Éducation nationale",
    "DSDEN": "direction des services départementaux de l'Éducation nationale",
    "EMC": "enseignement moral et civique",
    "EPS": "éducation physique et sportive",
    "EVAR": "éducation à la vie affective et relationnelle (école)",
    "EVARS": "éducation à la vie affective et relationnelle, et à la sexualité (collège et lycée)",
    "IEN": "inspecteur ou inspectrice de l'Éducation nationale (circonscription)",
    "ISSR": "indemnité de sujétions spéciales de remplacement",
    "JO": "Journal officiel de la République française",
    "NOR": "numéro d'identification unique d'un texte officiel",
    "PAI": "projet d'accueil individualisé (santé)",
    "PAP": "plan d'accompagnement personnalisé",
    "PIAL": "pôle inclusif d'accompagnement localisé",
    "PPMS": "plan particulier de mise en sûreté",
    "PPRE": "programme personnalisé de réussite éducative",
    "PPS": "projet personnalisé de scolarisation",
    "REP": "réseau d'éducation prioritaire",
    "TRS": "titulaire remplaçant de secteur",
    "ZIL": "zone d'intervention localisée (ancien poste de remplaçant)",
}
_SIGLE_RX = re.compile(r"(?<![\w-])(" + "|".join(sorted(map(re.escape, SIGLES), key=len, reverse=True)) + r")(?![\w-])")
_SANS_SIGLE = "script|style|title|abbr|a|h1|h2|h3|button|option|select|summary|dt"


def sigles(html_text: str) -> str:
    """Explique chaque sigle à sa première apparition dans le texte de la page (balise abbr avec infobulle)."""
    vus: set[str] = set()
    parts = re.split(r"(<[^>]+>)", html_text)
    skip = 0
    for i, part in enumerate(parts):
        if part.startswith("<"):
            low = part.lower()
            if re.match(rf"<({_SANS_SIGLE})\b", low) and not low.endswith("/>"):
                skip += 1
            elif re.match(rf"</({_SANS_SIGLE})>", low):
                skip = max(0, skip - 1)
            continue
        if skip or not part.strip():
            continue

        def repl(m: re.Match) -> str:
            s = m.group(1)
            if s in vus:
                return s
            vus.add(s)
            return f"<abbr title=\"{esc(SIGLES[s], quote=True)}\">{s}</abbr>"

        parts[i] = _SIGLE_RX.sub(repl, part)
    return "".join(parts)


def lexique(texte: str | None = None) -> str:
    """Lexique des sigles : seulement ceux présents dans le texte fourni (tous si aucun texte)."""
    keys = [k for k in sorted(SIGLES, key=str.lower)
            if texte is None or re.search(rf"(?<![\w-]){re.escape(k)}(?![\w-])", texte)]
    if not keys:
        return ""
    rows = "".join(f"<div><dt>{k}</dt><dd>{esc(SIGLES[k])}</dd></div>" for k in keys)
    return f"<details class='lexique'><summary>Lexique des sigles</summary><dl>{rows}</dl></details>"


# --------------------------------------------------------------------------- page complète
FAVICON = ("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'><rect width='64' height='64' rx='14' "
           "fill='#2348c9'/><text x='32' y='40' font-family='Segoe UI,Arial,sans-serif' font-size='21' "
           "font-weight='800' fill='#ffffff' text-anchor='middle'>CCM</text></svg>")


def page(title: str, body: str, top: str = "", description: str = DESCRIPTION, chemin: str = "") -> str:
    """Page HTML complète. chemin = adresse de la page à partir de la racine du site (pour l'URL canonique)."""
    url = SITE_URL + chemin
    d = esc(description, quote=True)
    t = esc(title, quote=True)
    head = (f"<meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{esc(title)}</title><meta name='description' content=\"{d}\">"
            f"<link rel='canonical' href='{url}'>"
            f"<link rel='icon' href='favicon.svg' type='image/svg+xml'>"
            f"<meta name='theme-color' content='#2348c9'>"
            f"<meta property='og:type' content='website'><meta property='og:locale' content='fr_FR'>"
            f"<meta property='og:site_name' content='{SITE_NOM}'><meta property='og:title' content=\"{t}\">"
            f"<meta property='og:description' content=\"{d}\"><meta property='og:url' content='{url}'>"
            f"<meta property='og:image' content='{SITE_URL}partage.png'>"
            f"<meta property='og:image:width' content='1200'><meta property='og:image:height' content='630'>"
            f"<meta property='og:image:alt' content='Classe clé en main : activités, programmes et circulaires'>"
            f"<meta name='twitter:card' content='summary_large_image'>"
            f"<meta name='twitter:title' content=\"{t}\"><meta name='twitter:description' content=\"{d}\">"
            f"<meta name='twitter:image' content='{SITE_URL}partage.png'>"
            f"<style>{css()}</style>")
    return (f"<!DOCTYPE html><html lang='fr'><head>{head}</head><body>"
            f"<a class='skip' href='#contenu'>Aller au contenu</a>{top}"
            f"<main class='wrap' id='contenu' tabindex='-1'>{body}</main></body></html>")
