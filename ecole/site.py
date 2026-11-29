"""Génère l'espace « Classe clé en main » : accueil, activités, programmes et textes officiels.

Les contenus sont dans contenus/*.toml (modifiables sans toucher au code). Le statut de chaque texte
(en vigueur, bientôt obsolète, à venir, abrogé) est recalculé à chaque génération à partir des dates :
le site se met donc à jour tout seul à chaque passage de la veille hebdomadaire.

Usage : python -m ecole.site
"""
from __future__ import annotations

import json
import re
import tomllib
from datetime import date, datetime
from pathlib import Path

from veille.report import _md, _page, _section, _stats, _tag, _topbar, days_until, esc, fr_date

ROOT = Path(__file__).resolve().parent.parent
CONTENUS = ROOT / "contenus"
BIENTOT = 365  # un texte qui cesse de s'appliquer dans moins d'un an est « bientôt obsolète »

NIVEAUX = ["PS", "MS", "GS", "CP", "CE1", "CE2", "CM1", "CM2"]
CYCLE_DE = {"TPS": 1, "PS": 1, "MS": 1, "GS": 1, "CP": 2, "CE1": 2, "CE2": 2, "CM1": 3, "CM2": 3, "6e": 3}
CYCLES = {1: ("Cycle 1", "Maternelle · PS, MS, GS"), 2: ("Cycle 2", "CP, CE1, CE2"), 3: ("Cycle 3", "CM1, CM2")}
DOMAINES = {
    1: ["Langage oral et écrit", "Activités physiques", "Activités artistiques", "Outils mathématiques",
        "Se repérer dans le temps et l'espace", "Découvrir le vivant, la matière, les objets",
        "Vivre ensemble et EVAR"],
    2: ["Français", "Mathématiques", "Sciences / Questionner le monde", "Histoire-géographie / Espace et temps",
        "EMC", "Langues vivantes", "Arts plastiques", "Éducation musicale", "EPS", "EVAR"],
    3: ["Français", "Mathématiques", "Sciences et technologie", "Histoire-géographie", "EMC", "Langues vivantes",
        "Arts plastiques", "Éducation musicale", "EPS", "EVAR"],
}
STATUTS = {
    "en-vigueur": "En vigueur",
    "bientot": "Bientôt obsolète",
    "a-venir": "À venir",
    "abroge": "Abrogé / remplacé",
}
SOURCES = ("Contenus rédigés à partir des textes publiés au Bulletin officiel de l'Éducation nationale. "
           "Les résumés ne remplacent pas les textes : vérifie toujours la version en vigueur (liens fournis) "
           "et les circulaires de ton département (DSDEN), qui précisent l'application locale.")


# --------------------------------------------------------------------------- chargement
def _iso(v) -> str | None:
    if v is None or v == "":
        return None
    if isinstance(v, (date, datetime)):
        return v.isoformat()[:10]
    return str(v)[:10]


def _load(path: Path, key: str) -> list[dict]:
    with path.open("rb") as f:
        return tomllib.load(f).get(key, [])


def load_activites(base: Path = CONTENUS) -> list[dict]:
    acts: list[dict] = []
    for p in sorted((base / "activites").glob("*.toml")):
        acts += _load(p, "activite")
    return acts


def load_programmes(base: Path = CONTENUS) -> list[dict]:
    return _load(base / "programmes.toml", "programme")


def load_textes(base: Path = CONTENUS) -> list[dict]:
    return _load(base / "circulaires.toml", "texte")


def load_kit(base: Path = CONTENUS) -> dict:
    with (base / "kit.toml").open("rb") as f:
        return tomllib.load(f)


REQUIRED = {
    "activite": ("id", "titre", "cycle", "niveaux", "domaine", "competence", "duree", "objectif", "deroulement"),
    "programme": ("id", "titre", "cycle", "discipline", "reference", "application", "resume"),
    "texte": ("id", "titre", "nature", "reference", "theme", "resume"),
}


def check(acts: list[dict], progs: list[dict], textes: list[dict]) -> list[str]:
    """Liste les erreurs de saisie (champ manquant, identifiant en double, niveau inconnu…)."""
    errors, seen = [], set()
    for kind, rows in (("activite", acts), ("programme", progs), ("texte", textes)):
        for r in rows:
            rid = r.get("id", "?")
            for k in REQUIRED[kind]:
                if not r.get(k):
                    errors.append(f"{kind} {rid} : champ « {k} » manquant")
            if rid in seen:
                errors.append(f"{kind} {rid} : identifiant en double")
            seen.add(rid)
            if kind == "activite":
                if r.get("cycle") not in CYCLES:
                    errors.append(f"activite {rid} : cycle inconnu {r.get('cycle')}")
                bad = [n for n in r.get("niveaux", []) if CYCLE_DE.get(n) != r.get("cycle")]
                if bad:
                    errors.append(f"activite {rid} : niveau(x) {bad} hors du cycle {r.get('cycle')}")
                if not re.fullmatch(r"[a-z0-9-]+", rid):
                    errors.append(f"activite {rid} : l'identifiant ne doit contenir que a-z, 0-9 et -")
            if kind == "programme":
                for ph in r.get("application", []) + r.get("fin", []):
                    if not ph.get("niveaux") or not _iso(ph.get("date")):
                        errors.append(f"programme {rid} : phase sans niveaux ou sans date")
    return errors


# --------------------------------------------------------------------------- statuts
def statut_texte(t: dict, today: str) -> str:
    effet, fin = _iso(t.get("effet")), _iso(t.get("fin"))
    if effet and effet > today:
        return "a-venir"
    if fin and fin <= today:
        return "abroge"
    if fin and (days_until(fin, today) or 0) <= BIENTOT:
        return "bientot"
    return "en-vigueur"


def etat_niveau(p: dict, niveau: str, today: str) -> str | None:
    """État d'un programme pour un niveau donné (None si le programme ne vise pas ce niveau)."""
    start = next((_iso(ph["date"]) for ph in p.get("application", []) if niveau in ph["niveaux"]), None)
    if start is None:
        return None
    end = next((_iso(ph["date"]) for ph in p.get("fin", []) if niveau in ph["niveaux"]), None)
    if start > today:
        return "a-venir"
    if end and end <= today:
        return "abroge"
    if end and (days_until(end, today) or 0) <= BIENTOT:
        return "bientot"
    return "en-vigueur"


def statut_programme(p: dict, today: str) -> str:
    niveaux = {n for ph in p.get("application", []) for n in ph["niveaux"]}
    etats = {etat_niveau(p, n, today) for n in niveaux} - {None}
    for s in ("bientot", "en-vigueur", "a-venir"):
        if s in etats:
            return s
    return "abroge"


def _quand(iso: str, today: str, futur: str, passe: str) -> str:
    d = date.fromisoformat(iso)
    when = f"la rentrée {d.year}" if d.month in (8, 9) and d.day <= 5 else f"le {fr_date(iso)}"
    return f"{futur if iso > today else passe} {when}"


def phases_html(p: dict, today: str) -> str:
    out = []
    for ph in p.get("application", []):
        iso = _iso(ph["date"])
        out.append(f"<p class='phase'><b>{esc(', '.join(ph['niveaux']))}</b> : en vigueur "
                   f"{esc(_quand(iso, today, 'à partir de', 'depuis'))}</p>")
    for ph in p.get("fin", []):
        iso = _iso(ph["date"])
        out.append(f"<p class='phase'><b>{esc(', '.join(ph['niveaux']))}</b> : "
                   f"{esc(_quand(iso, today, 'remplacé à', 'remplacé depuis'))}</p>")
    return "".join(out)


# --------------------------------------------------------------------------- briques HTML
def _inline(text: str) -> str:
    """Markdown sur une ligne, sans le paragraphe englobant."""
    h = _md(text).strip()
    return h[3:-4] if h.startswith("<p>") and h.endswith("</p>") and h.count("<p>") == 1 else h


def _lien(url: str | None, label: str = "Lire le texte officiel") -> str:
    return f"<a href='{esc(url, quote=True)}' rel='noopener'>{esc(label)} ↗</a>" if url else ""


def _cycle_tag(c: int) -> str:
    return _tag(CYCLES[c][0], f"cy{c}")


def _statut_tag(s: str) -> str:
    return _tag(STATUTS[s], f"st-{s}")


def _ordre_domaine(cycle: int, dom: str) -> int:
    doms = DOMAINES.get(cycle, [])
    return doms.index(dom) if dom in doms else len(doms)


def _ul(items, cls: str = "") -> str:
    if not items:
        return ""
    return f"<ul{f' class={cls}' if cls else ''}>" + "".join(f"<li>{_inline(i)}</li>" for i in items) + "</ul>"


def fiche_html(a: dict) -> str:
    """Contenu complet d'une fiche d'activité (utilisé dans la liste et sur la page imprimable)."""
    parts = [f"<h4>Objectif</h4><p>{_inline(a['objectif'])}</p>"]
    if a.get("materiel"):
        parts.append("<h4>Matériel</h4>" + _ul(a["materiel"]))
    steps = "".join(f"<li>{_inline(s)}</li>" for s in a["deroulement"])
    parts.append(f"<h4>Déroulement</h4><ol>{steps}</ol>")
    diff = [x for x in (a.get("aide") and f"**Pour aider :** {a['aide']}",
                        a.get("defi") and f"**Pour aller plus loin :** {a['defi']}") if x]
    if diff:
        parts.append("<h4>Différenciation</h4>" + _ul(diff))
    if a.get("trace"):
        parts.append(f"<h4>Trace et évaluation</h4><p>{_inline(a['trace'])}</p>")
    if a.get("astuce"):
        parts.append(f"<div class='tip'><b>Astuce de remplaçant :</b> {_inline(a['astuce'])}</div>")
    return "<div class='fiche'>" + "".join(parts) + "</div>"


def _act_tags(a: dict) -> str:
    return (_cycle_tag(a["cycle"]) + _tag(" · ".join(a["niveaux"]), "date") + _tag(a["domaine"])
            + _tag(f"⏱ {a['duree']}") + (_tag(a["modalite"]) if a.get("modalite") else ""))


def activite_card(a: dict) -> str:
    q = " ".join(str(x) for x in (a["titre"], a["domaine"], a.get("sous_domaine"), a["competence"],
                                  a["objectif"], " ".join(a["niveaux"])) if x).lower()
    sous = f"{esc(a['sous_domaine'])} · " if a.get("sous_domaine") else ""
    return (f"<article class='card act cy{a['cycle']}' data-cycle='{a['cycle']}' data-niv='{esc(' '.join(a['niveaux']))}' "
            f"data-dom='{esc(a['domaine'], quote=True)}' data-q='{esc(q, quote=True)}'>"
            f"<div class='tags'>{_act_tags(a)}</div>"
            f"<h3><a href='activites/{a['id']}.html'>{esc(a['titre'])}</a></h3>"
            f"<p class='muted comp'>{sous}{esc(a['competence'])}</p>"
            f"<details><summary>Voir la fiche</summary>{fiche_html(a)}"
            f"<p class='noprint'><a class='btn ghost' href='activites/{a['id']}.html'>Fiche imprimable</a></p>"
            f"</details></article>")


def _filters_js(selector: str) -> str:
    """Filtres cycle / niveau / domaine / recherche, avec le cycle repris de l'adresse (#c1, #c2, #c3)."""
    return """
<script>
(function(){
  var items=[].slice.call(document.querySelectorAll('%s')), groups=[].slice.call(document.querySelectorAll('.grp'));
  var cyc=(location.hash.match(/^#c([123])$/)||[])[1]||'all', niv='', dom='', q='';
  var nivSel=document.getElementById('niv'), domSel=document.getElementById('dom'), s=document.getElementById('q');
  var count=document.getElementById('count'), empty=document.getElementById('empty');
  var allDoms=domSel?[].slice.call(domSel.options).map(function(o){return [o.value,o.text,o.dataset.c||''];}):[];
  function fillDoms(){
    if(!domSel) return;
    var keep=domSel.value; domSel.innerHTML='';
    allDoms.forEach(function(d){
      if(d[0]===''||cyc==='all'||d[2].split(' ').indexOf(cyc)>=0){
        var o=document.createElement('option'); o.value=d[0]; o.text=d[1]; o.dataset.c=d[2]; domSel.appendChild(o);
      }
    });
    domSel.value=[].some.call(domSel.options,function(o){return o.value===keep;})?keep:''; dom=domSel.value;
  }
  function apply(){
    var shown=0;
    items.forEach(function(e){
      var ok=(cyc==='all'||e.dataset.cycle===cyc)&&(!niv||(' '+e.dataset.niv+' ').indexOf(' '+niv+' ')>=0)
        &&(!dom||e.dataset.dom===dom)&&(!q||e.dataset.q.indexOf(q)>=0);
      e.style.display=ok?'':'none'; if(ok) shown++;
    });
    groups.forEach(function(g){ g.style.display=g.querySelector('[data-cycle]:not([style*="none"])')?'':'none'; });
    if(count) count.textContent=shown+' activité'+(shown>1?'s':'');
    if(empty) empty.style.display=shown?'none':'';
    document.querySelectorAll('.tools button[data-c]').forEach(function(b){ b.classList.toggle('on', b.dataset.c===cyc); });
  }
  document.querySelectorAll('.tools button[data-c]').forEach(function(b){
    b.addEventListener('click',function(){
      cyc=b.dataset.c; if(nivSel&&niv&&cyc!=='all'&&nivSel.querySelector('option[value="'+niv+'"]').dataset.c!==cyc){nivSel.value='';niv='';}
      try{history.replaceState(null,'',cyc==='all'?location.pathname:'#c'+cyc);}catch(e){}
      fillDoms(); apply();
    });
  });
  if(nivSel) nivSel.addEventListener('change',function(){
    niv=nivSel.value; var c=niv?nivSel.selectedOptions[0].dataset.c:''; if(c&&cyc!==c){cyc=c; fillDoms();} apply();
  });
  if(domSel) domSel.addEventListener('change',function(){ dom=domSel.value; apply(); });
  if(s) s.addEventListener('input',function(){ q=s.value.trim().toLowerCase(); apply(); });
  fillDoms(); apply();
})();
</script>
""" % selector


TABS_JS = """
<script>
(function(){
  var theme='all', q='';
  var cards=[].slice.call(document.querySelectorAll('.txt')), secs=[].slice.call(document.querySelectorAll('section.st'));
  var empty=document.getElementById('empty');
  function apply(){
    var shown=0;
    cards.forEach(function(c){
      var ok=(theme==='all'||c.dataset.theme===theme)&&(!q||c.dataset.q.indexOf(q)>=0);
      c.style.display=ok?'':'none'; if(ok) shown++;
    });
    secs.forEach(function(s){
      var n=s.querySelectorAll('.txt:not([style*="none"])').length;
      s.style.display=n?'':'none'; var b=s.querySelector('h2 .count'); if(b) b.textContent=n;
    });
    if(empty) empty.style.display=shown?'none':'';
  }
  document.querySelectorAll('.tools button[data-t]').forEach(function(b){
    b.addEventListener('click',function(){
      document.querySelectorAll('.tools button[data-t]').forEach(function(x){x.classList.remove('on');});
      b.classList.add('on'); theme=b.dataset.t; apply();
    });
  });
  var s=document.getElementById('q');
  if(s) s.addEventListener('input',function(){ q=s.value.trim().toLowerCase(); apply(); });
})();
</script>
"""

NIV_JS = """
<script>
(function(){
  var btns=[].slice.call(document.querySelectorAll('.tools button[data-n]')), panes=[].slice.call(document.querySelectorAll('.mc-pane'));
  function show(n){
    btns.forEach(function(b){ b.classList.toggle('on', b.dataset.n===n); });
    panes.forEach(function(p){ p.style.display=p.dataset.n===n?'':'none'; });
    try{ localStorage.setItem('classe-niveau', n); }catch(e){}
  }
  btns.forEach(function(b){ b.addEventListener('click', function(){ show(b.dataset.n); }); });
  var saved=null; try{ saved=localStorage.getItem('classe-niveau'); }catch(e){}
  show(btns.some(function(b){return b.dataset.n===saved;})?saved:(btns[0]&&btns[0].dataset.n));
})();
</script>
"""


def _footer() -> str:
    return f"<p class='warn'>{esc(SOURCES)}</p>"


def _write(path: Path, html_text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html_text, encoding="utf-8")


# --------------------------------------------------------------------------- pages
def page_activites(acts: list[dict]) -> str:
    acts = sorted(acts, key=lambda a: (a["cycle"], _ordre_domaine(a["cycle"], a["domaine"]),
                                       NIVEAUX.index(a["niveaux"][0]) if a["niveaux"][0] in NIVEAUX else 0))
    per_cycle = {c: sum(1 for a in acts if a["cycle"] == c) for c in CYCLES}
    doms: dict[str, set] = {}
    for a in acts:
        doms.setdefault(a["domaine"], set()).add(str(a["cycle"]))
    dom_opts = "<option value=''>Tous les domaines</option>" + "".join(
        f"<option value='{esc(d, quote=True)}' data-c='{' '.join(sorted(doms[d]))}'>{esc(d)}</option>"
        for d in sorted(doms, key=lambda d: (min(int(x) for x in doms[d]), _ordre_domaine(min(int(x) for x in doms[d]), d))))
    niv_opts = "<option value=''>Tous les niveaux</option>" + "".join(
        f"<option value='{n}' data-c='{CYCLE_DE[n]}'>{n}</option>" for n in NIVEAUX)
    body = [
        "<div class='hero'><p class='eyebrow'>Activités clés en main</p><h1>Une séance prête pour chaque domaine</h1>"
        "<p class='lead'>Des fiches courtes, avec peu de matériel, pour tenir une classe dès la première heure. "
        "Chaque fiche indique le domaine, la compétence du programme visée, la durée, le déroulement et une trace.</p>",
        _stats([(len(acts), "activités")] + [(per_cycle[c], f"{CYCLES[c][0]} · {CYCLES[c][1]}") for c in CYCLES])
        + "</div>",
        "<div class='tools'>" + "".join(
            f"<button data-c='{k}'>{t}</button>" for k, t in
            [("all", "Tous les cycles")] + [(str(c), CYCLES[c][0]) for c in CYCLES])
        + f"<select id='niv' aria-label='Niveau'>{niv_opts}</select>"
        + f"<select id='dom' aria-label='Domaine'>{dom_opts}</select>"
        + "<input id='q' type='search' placeholder='Rechercher : fractions, comptine, débat…' aria-label='Rechercher'>"
        + "<span id='count' class='muted'></span></div>",
    ]
    for c in CYCLES:
        group = [a for a in acts if a["cycle"] == c]
        if not group:
            continue
        body.append(f"<section class='grp'>{_section(f'{CYCLES[c][0]} · {CYCLES[c][1]}', len(group))}")
        current = None
        for a in group:
            if a["domaine"] != current:
                if current is not None:
                    body.append("</div>")
                current = a["domaine"]
                body.append(f"<div class='grp'><h3 class='dom'>{esc(current)}</h3>")
            body.append(activite_card(a))
        body.append("</div></section>")
    body.append("<p id='empty' class='empty' style='display:none'>Aucune activité ne correspond à ces filtres.</p>")
    body.append(_footer())
    return _page("Activités clés en main — Classe clé en main", "\n".join(body) + _filters_js(".act"),
                 top=_topbar("", "act"))


def page_fiche(a: dict, prog_titles: dict[str, str]) -> str:
    prog = ""
    if a.get("programme") and a["programme"] in prog_titles:
        prog = (f"<p class='muted'>Programme de référence : <a href='../programmes.html#{a['programme']}'>"
                f"{esc(prog_titles[a['programme']])}</a></p>")
    body = (f"<p class='noprint back'><a href='../activites.html#c{a['cycle']}'>← Toutes les activités du "
            f"{CYCLES[a['cycle']][0].lower()}</a></p>"
            f"<div class='hero'><p class='eyebrow'>Fiche d'activité · {esc(a['domaine'])}</p>"
            f"<h1>{esc(a['titre'])}</h1><div class='tags'>{_act_tags(a)}</div>"
            f"<p class='lead'>{esc(a.get('sous_domaine') + ' · ' if a.get('sous_domaine') else '')}"
            f"Compétence visée : {esc(a['competence'])}</p>{prog}"
            f"<p class='noprint'><button class='btn' onclick='window.print()'>Imprimer la fiche</button></p></div>"
            f"<div class='card cy{a['cycle']}'>{fiche_html(a)}</div>{_footer()}")
    return _page(f"{a['titre']} — fiche d'activité", body, top=_topbar("../", "act"))


def _matrice(progs: list[dict], today: str) -> str:
    """« Ma classe aujourd'hui » : pour chaque niveau, les programmes qui s'appliquent à la date du jour."""
    rows = [("Maternelle", ["PS", "MS", "GS"])] + [(n, [n]) for n in NIVEAUX[3:]]
    tools = "<div class='tools'>" + "".join(f"<button data-n='{esc(lbl)}'>{esc(lbl)}</button>" for lbl, _ in rows) + "</div>"
    panes = []
    for lbl, nivs in rows:
        lines = []
        for p in progs:
            etats = [etat_niveau(p, n, today) for n in nivs]
            etat = next((e for e in etats if e in ("bientot", "en-vigueur")), None)
            if not etat:
                continue
            suite = [x for x in progs if x is not p and x.get("discipline") == p.get("discipline")
                     and any(etat_niveau(x, n, today) == "a-venir" for n in nivs)]
            note = (f" <span class='muted'>→ remplacé {esc(_quand(_iso(ph['date']), today, 'à', 'depuis'))}</span>"
                    if etat == "bientot" and (ph := next((ph for ph in p.get("fin", []) if set(nivs) & set(ph["niveaux"])), None))
                    else "")
            if suite and not note:
                note = " <span class='muted'>→ nouveau programme annoncé</span>"
            lines.append((p["discipline"], f"<tr><th>{esc(p['discipline'])}</th><td><a href='#{p['id']}'>"
                                           f"{esc(p['titre'])}</a> {_statut_tag(etat)}{note}</td></tr>"))
        lines.sort(key=lambda x: x[0])
        panes.append(f"<div class='mc-pane' data-n='{esc(lbl)}'><table class='mc'>{''.join(l for _, l in lines)}</table></div>")
    return tools + "".join(panes)


def programme_card(p: dict, today: str) -> str:
    st = statut_programme(p, today)
    meta = " · ".join(esc(x) for x in (p.get("reference"), p.get("bo")) if x)
    points = _ul(p.get("points"))
    remplace = f"<p class='muted'>Remplace : {esc(p['remplace'])}</p>" if p.get("remplace") else ""
    tip = f"<div class='tip'><b>En remplacement :</b> {_inline(p['pour_toi'])}</div>" if p.get("pour_toi") else ""
    cycles = p["cycle"] if isinstance(p["cycle"], list) else [p["cycle"]]
    return (f"<article class='card prog st-{st}' id='{p['id']}'>"
            f"<div class='tags'>{''.join(_cycle_tag(c) for c in cycles)}{_tag(p['discipline'])}{_statut_tag(st)}</div>"
            f"<h3>{esc(p['titre'])}</h3><p class='muted'>{meta}</p>{phases_html(p, today)}{remplace}"
            f"{_md(p['resume'])}{f'<h4>À retenir</h4>{points}' if points else ''}{tip}"
            f"<p class='muted'>{_lien(p.get('lien'))}</p></article>")


def page_programmes(progs: list[dict], today: str) -> str:
    counts = {s: sum(1 for p in progs if statut_programme(p, today) == s) for s in STATUTS}
    body = [
        "<div class='hero'><p class='eyebrow'>Programmes scolaires</p><h1>Les programmes du premier degré</h1>"
        f"<p class='lead'>Ce qui s'applique dans chaque classe, avec un résumé de chaque programme. Plusieurs programmes "
        f"changent niveau par niveau entre 2025 et 2027 : vérifie le niveau avant de préparer. Situation au {fr_date(today)}.</p>",
        _stats([(counts["en-vigueur"] + counts["bientot"], "programmes appliqués aujourd'hui"),
                (counts["bientot"], "bientôt remplacés", "hot" if counts["bientot"] else ""),
                (counts["a-venir"], "à venir"), (counts["abroge"], "abrogés")]) + "</div>",
        _section("Ma classe aujourd'hui")
        + "<p class='muted'>Choisis le niveau de la classe où tu remplaces : voici les programmes à suivre aujourd'hui.</p>"
        + _matrice(progs, today),
    ]
    for c in CYCLES:
        group = [p for p in progs if c in (p["cycle"] if isinstance(p["cycle"], list) else [p["cycle"]])]
        if not group:
            continue
        group.sort(key=lambda p: (["en-vigueur", "bientot", "a-venir", "abroge"].index(statut_programme(p, today)),
                                  p["discipline"]))
        live = [p for p in group if statut_programme(p, today) != "abroge"]
        old = [p for p in group if statut_programme(p, today) == "abroge"]
        body.append(_section(f"{CYCLES[c][0]} · {CYCLES[c][1]}", len(live)))
        body += [programme_card(p, today) for p in live]
        if old:
            body.append(f"<details><summary>{len(old)} programme(s) abrogé(s)</summary>"
                        + "".join(programme_card(p, today) for p in old) + "</details>")
    body.append(_footer())
    return _page("Programmes scolaires — Classe clé en main", "\n".join(body) + NIV_JS, top=_topbar("", "prog"))


def texte_card(t: dict, today: str) -> str:
    st = statut_texte(t, today)
    effet, fin = _iso(t.get("effet")), _iso(t.get("fin"))
    dates = []
    if effet:
        approx = "prévu " if t.get("date_approx") else ""
        dates.append(_tag(f"{approx}{'s’applique' if effet > today else 'en vigueur depuis'} le {fr_date(effet)}", "date"))
        if effet > today and (n := days_until(effet, today)) is not None:
            dates.append(_tag(f"dans {n} jours" if n <= 60 else f"dans {round(n / 30.44)} mois"))
    if fin:
        dates.append(_tag(f"{'fin prévue' if fin > today else 'fin'} le {fr_date(fin)}", "urgent" if st == "bientot" else ""))
    meta = " · ".join(esc(x) for x in (t.get("reference"), t.get("bo")) if x)
    motif = f"<p class='muted'><b>Pourquoi :</b> {esc(t['fin_motif'])}</p>" if t.get("fin_motif") and fin else ""
    remplace = f"<p class='muted'>Remplace : {esc(t['remplace'])}</p>" if t.get("remplace") else ""
    tip = f"<div class='tip'><b>Pour toi, remplaçant :</b> {_inline(t['pour_toi'])}</div>" if t.get("pour_toi") else ""
    verif = f"<p class='muted'>⚠ {esc(t['verif'])}</p>" if t.get("verif") else ""
    q = " ".join(str(x) for x in (t["titre"], t["reference"], t.get("bo"), t["theme"], t["resume"]) if x).lower()
    return (f"<article class='card txt st-{st}' data-theme='{esc(t['theme'], quote=True)}' data-q='{esc(q, quote=True)}'>"
            f"<div class='tags'>{_tag(t['nature'], 'k-jo')}{_tag(t['theme'])}{_statut_tag(st)}{''.join(dates)}</div>"
            f"<h3>{esc(t['titre'])}</h3><p class='muted'>{meta}</p>{motif}{remplace}{_md(t['resume'])}{tip}{verif}"
            f"<p class='muted'>{_lien(t.get('lien'))}</p></article>")


def page_circulaires(textes: list[dict], today: str) -> str:
    by = {s: [t for t in textes if statut_texte(t, today) == s] for s in STATUTS}
    by["a-venir"].sort(key=lambda t: _iso(t.get("effet")) or "9999")
    by["bientot"].sort(key=lambda t: _iso(t.get("fin")) or "9999")
    by["en-vigueur"].sort(key=lambda t: (t["theme"], t["titre"]))
    by["abroge"].sort(key=lambda t: _iso(t.get("fin")) or "", reverse=True)
    themes = sorted({t["theme"] for t in textes})
    body = [
        "<div class='hero'><p class='eyebrow'>Textes officiels</p><h1>Circulaires et textes de référence</h1>"
        f"<p class='lead'>Les textes utiles à un enseignant remplaçant du premier degré : ceux qui s'appliquent, ceux "
        f"qui vont bientôt être remplacés et ceux qui sont annoncés. Classement recalculé automatiquement au "
        f"{fr_date(today)}.</p>",
        _stats([(len(by["en-vigueur"]), "en vigueur"), (len(by["bientot"]), "bientôt obsolètes", "hot" if by["bientot"] else ""),
                (len(by["a-venir"]), "à venir"), (len(by["abroge"]), "abrogés (archives)")]) + "</div>",
        "<div class='tools'>" + "<button data-t='all' class=on>Tous les thèmes</button>"
        + "".join(f"<button data-t='{esc(th, quote=True)}'>{esc(th)}</button>" for th in themes)
        + "<input id='q' type='search' placeholder='Rechercher : natation, sortie, PPMS…' aria-label='Rechercher'></div>",
    ]
    intro = {
        "en-vigueur": "Textes applicables aujourd'hui.",
        "bientot": "Encore applicables, mais leur remplacement est daté (moins d'un an).",
        "a-venir": "Publiés ou annoncés, pas encore applicables.",
        "abroge": "Textes remplacés : utile pour repérer une consigne périmée encore affichée dans une école.",
    }
    for s in ("en-vigueur", "bientot", "a-venir", "abroge"):
        rows = by[s]
        if not rows:
            continue
        cards = "".join(texte_card(t, today) for t in rows)
        if s == "abroge":
            body.append(f"<section class='st'>{_section(STATUTS[s], len(rows))}<p class='muted'>{intro[s]}</p>"
                        f"<details><summary>Afficher les textes abrogés</summary>{cards}</details></section>")
        else:
            body.append(f"<section class='st' id='{s}'>{_section(STATUTS[s], len(rows))}"
                        f"<p class='muted'>{intro[s]}</p>{cards}</section>")
    body.append("<p id='empty' class='empty' style='display:none'>Aucun texte ne correspond.</p>")
    body.append(_footer())
    return _page("Circulaires — Classe clé en main", "\n".join(body) + TABS_JS, top=_topbar("", "circ"))


WEB_JS = """
<script>
(function(){
  var cyc='all', niv='', mat='', src='', nouv=false, q='';
  var cards=[].slice.call(document.querySelectorAll('.web')), count=document.getElementById('count');
  var empty=document.getElementById('empty');
  function has(list, v){ return (' '+list+' ').indexOf(' '+v+' ')>=0; }
  function apply(){
    var shown=0;
    cards.forEach(function(c){
      var ok=(cyc==='all'||has(c.dataset.cycles,cyc))&&(!niv||has(c.dataset.niv,niv)||(c.dataset.niv===''&&has(c.dataset.cycles,c.dataset.nc)))
        &&(!mat||c.dataset.mat.split('|').indexOf(mat)>=0)&&(!src||c.dataset.src===src)
        &&(!nouv||c.dataset.new==='1')&&(!q||c.dataset.q.indexOf(q)>=0);
      c.style.display=ok?'':'none'; if(ok) shown++;
    });
    if(count) count.textContent=shown+' article'+(shown>1?'s':'');
    if(empty) empty.style.display=shown?'none':'';
  }
  document.querySelectorAll('.tools button[data-c]').forEach(function(b){
    b.addEventListener('click',function(){
      document.querySelectorAll('.tools button[data-c]').forEach(function(x){x.classList.remove('on');});
      b.classList.add('on'); cyc=b.dataset.c; apply();
    });
  });
  function sel(id, fn){ var e=document.getElementById(id); if(e) e.addEventListener('change',function(){ fn(e); apply(); }); }
  sel('niv', function(e){ niv=e.value; cards.forEach(function(c){ c.dataset.nc=e.value?e.selectedOptions[0].dataset.c:''; }); });
  sel('mat', function(e){ mat=e.value; });
  sel('src', function(e){ src=e.value; });
  var n=document.getElementById('nouv'); if(n) n.addEventListener('change',function(){ nouv=n.checked; apply(); });
  var s=document.getElementById('q'); if(s) s.addEventListener('input',function(){ q=s.value.trim().toLowerCase(); apply(); });
  apply();
})();
</script>
"""
NOUVEAU_JOURS = 8


def load_web(path: Path | None = None) -> dict:
    from .decouverte import STORE, load_store

    return load_store(path or STORE)


def _is_new(it: dict, today: str) -> bool:
    n = days_until(it.get("trouve_le"), today)
    d = days_until(it.get("date") or it.get("trouve_le"), today)
    return n is not None and -NOUVEAU_JOURS <= n <= 0 and d is not None and d >= -30


def web_card(it: dict, today: str) -> str:
    niv = it.get("niveaux") or []
    tags = "".join(_cycle_tag(c) for c in it.get("cycles", []) if c in CYCLES)
    tags += _tag(" · ".join(niv), "date") if niv else ""
    tags += "".join(_tag(m) for m in it.get("matieres", []) if m != "Autre")
    if _is_new(it, today):
        tags = _tag("Nouveau", "urgent") + tags
    q = " ".join([it["titre"], it.get("extrait", ""), it["source"], " ".join(it.get("matieres", []))]).lower()
    when = f"publié le {fr_date(it['date'])}" if it.get("date") else f"trouvé le {fr_date(it.get('trouve_le'))}"
    ext = f"<p>{esc(it['extrait'])}</p>" if it.get("extrait") else ""
    return (f"<article class='card web' data-cycles='{' '.join(map(str, it.get('cycles', [])))}' "
            f"data-niv='{esc(' '.join(niv))}' data-mat='{esc('|'.join(it.get('matieres', [])), quote=True)}' "
            f"data-src='{esc(it['source'], quote=True)}' data-new='{1 if _is_new(it, today) else 0}' "
            f"data-q='{esc(q, quote=True)}'><div class='tags'>{tags}</div>"
            f"<h3><a href='{esc(it['lien'], quote=True)}' rel='noopener' target='_blank'>{esc(it['titre'])} ↗</a></h3>"
            f"<p class='muted'><a href='{esc(it.get('site') or it['lien'], quote=True)}' rel='noopener' "
            f"target='_blank'>{esc(it['source'])}</a> · {esc(when)}"
            f"{' · niveau estimé d’après le site' if it.get('cycle_estime') else ''}</p>"
            f"{ext}</article>")


def page_web(store: dict, today: str) -> str:
    items = store.get("items", [])
    status = store.get("sources", {})
    nouveaux = sum(1 for it in items if _is_new(it, today))
    mats = sorted({m for it in items for m in it.get("matieres", [])}, key=lambda m: (m == "Autre", m))
    srcs = sorted({it["source"] for it in items})
    maj = f"Dernière recherche le {fr_date(store['maj'])}." if store.get("maj") else "Aucune recherche effectuée pour l'instant."
    body = [
        "<div class='hero'><p class='eyebrow'>Trouvées sur le web</p><h1>Les nouvelles activités des enseignants</h1>"
        "<p class='lead'>Chaque semaine, le site lit les publications de blogs et de sites d'enseignants, les classe par "
        f"cycle, niveau et matière, et te les montre ici. Clique pour ouvrir l'activité sur le site de son auteur. {esc(maj)}</p>",
        _stats([(len(items), "articles des 12 derniers mois"), (nouveaux, "nouveaux cette semaine", "hot" if nouveaux else ""),
                (sum(1 for s in status.values() if s.get("ok")), "sites lus avec succès")]) + "</div>",
    ]
    if items:
        body.append(
            "<div class='tools'>" + "".join(
                f"<button data-c='{k}'{' class=on' if k == 'all' else ''}>{t}</button>"
                for k, t in [("all", "Tous les cycles")] + [(str(c), CYCLES[c][0]) for c in CYCLES])
            + "<select id='niv' aria-label='Niveau'><option value=''>Tous les niveaux</option>"
            + "".join(f"<option value='{n}' data-c='{CYCLE_DE[n]}'>{n}</option>" for n in NIVEAUX) + "</select>"
            + "<select id='mat' aria-label='Matière'><option value=''>Toutes les matières</option>"
            + "".join(f"<option value='{esc(m, quote=True)}'>{esc(m)}</option>" for m in mats) + "</select>"
            + "<select id='src' aria-label='Site'><option value=''>Tous les sites</option>"
            + "".join(f"<option value='{esc(s, quote=True)}'>{esc(s)}</option>" for s in srcs) + "</select>"
            + "<label class='muted'><input id='nouv' type='checkbox'> Nouveautés seulement</label>"
            + "<input id='q' type='search' placeholder='Rechercher : fluence, Noël, fractions…' aria-label='Rechercher'>"
            + "<span id='count' class='muted'></span></div>")
        body += [web_card(it, today) for it in items]
        body.append("<p id='empty' class='empty' style='display:none'>Aucun article ne correspond à ces filtres.</p>")
    else:
        body.append("<p class='empty'>Rien pour l'instant : la recherche se lance chaque semaine "
                    "(ou à la main avec <code>python -m ecole.decouverte</code>).</p>")
    rows = "".join(
        f"<li><span class='t'>{esc(name)}</span><span class='s'>"
        f"{esc(str(st.get('articles', 0)) + ' article(s)') if st.get('ok') else 'flux indisponible'}</span></li>"
        for name, st in sorted(status.items()))
    body.append(_section("Sites suivis", len(status))
                + "<p class='muted'>Pour ajouter un site, ajoute son flux RSS dans <code>contenus/sources.toml</code>. "
                  "Le niveau et la matière sont devinés à partir du titre et des catégories de l'article : en cas de "
                  "doute, vérifie sur la page de l'auteur.</p>"
                + (f"<ul class='list plain'>{rows}</ul>" if rows else ""))
    body.append("<p class='warn'>Ces activités appartiennent à leurs auteurs : le site n'en affiche qu'un court extrait et "
                "renvoie vers leur page. Respecte les conditions d'utilisation de chaque site (usage en classe, "
                "pas de rediffusion).</p>")
    return _page("Sur le web — Classe clé en main", "\n".join(body) + WEB_JS, top=_topbar("", "web"))


def prochaines_echeances(progs: list[dict], textes: list[dict], today: str, limit: int = 6) -> list[tuple[str, str, str]]:
    """(date, libellé, lien) des prochains changements, programmes et textes confondus."""
    ev = []
    for t in textes:
        effet, fin = _iso(t.get("effet")), _iso(t.get("fin"))
        if effet and effet > today:
            ev.append((effet, f"{t['titre']}{' (date prévisionnelle)' if t.get('date_approx') else ''}",
                       "circulaires.html#a-venir"))
        elif fin and today < fin and (days_until(fin, today) or 0) <= BIENTOT:
            ev.append((fin, f"Fin : {t['titre']}", "circulaires.html#bientot"))
    for p in progs:
        for ph in p.get("application", []):
            d = _iso(ph["date"])
            if d > today:
                ev.append((d, f"{p['titre']} : {', '.join(ph['niveaux'])}", f"programmes.html#{p['id']}"))
    seen, out = set(), []
    for e in sorted(ev):
        if e[1] not in seen:
            seen.add(e[1])
            out.append(e)
    return out[:limit]


def page_accueil(acts, progs, textes, kit: dict, today: str, web: dict | None = None) -> str:
    st_t = [statut_texte(t, today) for t in textes]
    nb_prog = sum(1 for p in progs if statut_programme(p, today) in ("en-vigueur", "bientot"))
    body = [
        "<div class='hero'><p class='eyebrow'>Enseignant remplaçant · premier degré</p><h1>Classe clé en main</h1>"
        "<p class='lead'>Des activités prêtes à l'emploi pour chaque cycle et chaque domaine, les programmes en vigueur "
        f"résumés et les circulaires à connaître. Mis à jour le {fr_date(today)}.</p>",
        _stats([(len(acts), "activités clés en main"), (nb_prog, "programmes appliqués"),
                (st_t.count("en-vigueur"), "textes en vigueur"),
                (st_t.count("bientot"), "bientôt obsolètes", "hot" if "bientot" in st_t else ""),
                (st_t.count("a-venir"), "textes à venir")]) + "</div>",
        _section("Choisis ton cycle", None, "<a class='more' href='activites.html'>Toutes les activités →</a>"),
        "<div class='grid3'>" + "".join(
            f"<a class='tile cy{c}' href='activites.html#c{c}'><b>{CYCLES[c][0]}</b><span>{CYCLES[c][1]} · "
            f"{sum(1 for a in acts if a['cycle'] == c)} activités</span></a>" for c in CYCLES) + "</div>",
    ]
    recents = (web or {}).get("items", [])[:6]
    if recents:
        nb_new = sum(1 for it in (web or {}).get("items", []) if _is_new(it, today))
        body.append(_section("Nouveau sur les blogs d'enseignants", nb_new or None,
                             "<a class='more' href='sur-le-web.html'>Toutes les trouvailles →</a>")
                    + "<p class='muted'>Trouvé automatiquement chaque semaine sur les sites d'enseignants suivis.</p>"
                    + "".join(web_card(it, today) for it in recents))
    ev = prochaines_echeances(progs, textes, today)
    if ev:
        body.append(_section("Ce qui change bientôt", None, "<a class='more' href='circulaires.html'>Tous les textes →</a>"))
        body.append("<ul class='list'>" + "".join(
            f"<li><a href='{href}'><span class='t'>{esc(label)}</span><span class='s'>{esc(fr_date(d))}</span></a></li>"
            for d, label, href in ev) + "</ul>")
    if kit.get("arrivee"):
        body.append(_section("En arrivant dans une classe") + "<div class='card'><ul class='check'>" + "".join(
            f"<li>{_inline(x['texte'])}</li>" for x in kit["arrivee"]) + "</ul></div>")
    if kit.get("flash"):
        body.append(_section("Activités flash (5 à 10 minutes)", len(kit["flash"]))
                    + "<p class='muted'>Pour une transition, un retour de récréation ou une fin de séance plus rapide que prévu.</p>"
                    + "<div class='grid3'>" + "".join(
                        f"<div class='card flash'><div class='tags'>{''.join(_cycle_tag(c) for c in f['cycles'])}</div>"
                        f"<h3>{esc(f['titre'])}</h3><p>{_inline(f['texte'])}</p></div>" for f in kit["flash"]) + "</div>")
    body.append(_section("Autres outils") + "<ul class='list'>"
                "<li><a href='sur-le-web.html'><span class='t'>Activités trouvées sur les blogs d'enseignants</span>"
                "<span class='s'>mise à jour chaque semaine</span></a></li>"
                "<li><a href='programmes.html'><span class='t'>Quel programme pour ma classe ?</span>"
                "<span class='s'>programmes par niveau</span></a></li>"
                "<li><a href='circulaires.html'><span class='t'>Circulaires en vigueur, bientôt obsolètes, à venir</span>"
                "<span class='s'>textes officiels</span></a></li>"
                "<li><a href='veille.html'><span class='t'>Veille Code du travail</span>"
                "<span class='s'>rapports hebdomadaires</span></a></li></ul>")
    body.append(_footer())
    return _page("Classe clé en main — enseignant remplaçant", "\n".join(body), top=_topbar("", "home"))


# --------------------------------------------------------------------------- génération
def build(docs_dir: Path, today: str | None = None, base: Path = CONTENUS, web_path: Path | None = None) -> dict:
    today = today or date.today().isoformat()
    acts, progs, textes, kit = load_activites(base), load_programmes(base), load_textes(base), load_kit(base)
    errors = check(acts, progs, textes)
    if errors:
        raise ValueError("Contenus invalides :\n- " + "\n- ".join(errors))
    web = load_web(web_path)
    _write(docs_dir / "index.html", page_accueil(acts, progs, textes, kit, today, web))
    _write(docs_dir / "activites.html", page_activites(acts))
    _write(docs_dir / "sur-le-web.html", page_web(web, today))
    _write(docs_dir / "programmes.html", page_programmes(progs, today))
    _write(docs_dir / "circulaires.html", page_circulaires(textes, today))
    fiches = docs_dir / "activites"
    titles = {p["id"]: p["titre"] for p in progs}
    keep = set()
    for a in acts:
        keep.add(f"{a['id']}.html")
        _write(fiches / f"{a['id']}.html", page_fiche(a, titles))
    for old in fiches.glob("*.html"):  # fiche supprimée des contenus : on retire sa page
        if old.name not in keep:
            old.unlink()
    summary = {"activites": len(acts), "programmes": len(progs), "textes": len(textes),
               "web": len(web.get("items", [])),
               "statuts": {s: sum(1 for t in textes if statut_texte(t, today) == s) for s in STATUTS}}
    return summary


def main() -> None:
    from veille.config import load_config
    from veille.main import PARIS

    cfg = load_config()
    today = datetime.now(PARIS).date().isoformat()
    print(json.dumps(build(cfg.docs_dir, today), ensure_ascii=False))


if __name__ == "__main__":
    main()
