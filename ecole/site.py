"""Génère le site « Classe clé en main » : accueil, activités d'enseignants, programmes et textes officiels.

- Activités : uniquement des activités créées et publiées par des enseignants sur leurs sites, trouvées
  automatiquement (voir ecole/decouverte.py) ; le site affiche un court extrait et renvoie vers l'auteur.
- Programmes et circulaires : contenus/*.toml. Leur statut (en vigueur, bientôt obsolète, à venir, abrogé)
  est recalculé à chaque génération à partir des dates.

Usage : python -m ecole.site
"""
from __future__ import annotations

import json
import shutil
import tomllib
from datetime import date, datetime
from pathlib import Path

from .rendu import days_until, esc, fr_date, md_html, page, section, stats, tag, topbar
from .seances import COMPETENCES, DOMAINES, check_seances, load_seances, page_fiche, page_seances

ROOT = Path(__file__).resolve().parent.parent
CONTENUS = ROOT / "contenus"
DOCS = ROOT / "docs"
BIENTOT = 365  # un texte qui cesse de s'appliquer dans moins d'un an est « bientôt obsolète »
NOUVEAU_JOURS = 8

NIVEAUX = ["PS", "MS", "GS", "CP", "CE1", "CE2", "CM1", "CM2"]
CYCLE_DE = {"TPS": 1, "PS": 1, "MS": 1, "GS": 1, "CP": 2, "CE1": 2, "CE2": 2, "CM1": 3, "CM2": 3, "6e": 3}
CYCLES = {1: ("Cycle 1", "Maternelle · PS, MS, GS"), 2: ("Cycle 2", "CP, CE1, CE2"), 3: ("Cycle 3", "CM1, CM2")}
STATUTS = {
    "en-vigueur": "En vigueur",
    "bientot": "Bientôt obsolète",
    "a-venir": "À venir",
    "abroge": "Abrogé / remplacé",
}
SOURCES = ("Programmes et circulaires résumés à partir des textes publiés au Bulletin officiel et par la DSDEN du "
           "Haut-Rhin. "
           "Les résumés ne remplacent pas les textes : vérifie toujours la version en vigueur (liens fournis).")
# pages produites par d'anciennes versions du site, supprimées à la génération
OBSOLETES = ["sur-le-web.html", "veille.html", "a-venir.html", "feed.xml", "activites", "rapports"]


def paris_today() -> str:
    try:
        from zoneinfo import ZoneInfo

        return datetime.now(ZoneInfo("Europe/Paris")).date().isoformat()
    except Exception:  # pragma: no cover — Windows sans tzdata
        return date.today().isoformat()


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


def load_programmes(base: Path = CONTENUS) -> list[dict]:
    return _load(base / "programmes.toml", "programme")


def load_textes(base: Path = CONTENUS) -> list[dict]:
    return _load(base / "circulaires.toml", "texte")


def load_kit(base: Path = CONTENUS) -> dict:
    with (base / "kit.toml").open("rb") as f:
        return tomllib.load(f)


def load_web(path: Path | None = None) -> dict:
    from .decouverte import STORE, load_store

    return load_store(path or STORE)


REQUIRED = {
    "programme": ("id", "titre", "cycle", "discipline", "reference", "application", "resume"),
    "texte": ("id", "titre", "nature", "reference", "theme", "resume"),
}


def check(progs: list[dict], textes: list[dict]) -> list[str]:
    """Liste les erreurs de saisie (champ manquant, identifiant en double, phase sans date…)."""
    errors, seen = [], set()
    for kind, rows in (("programme", progs), ("texte", textes)):
        for r in rows:
            rid = r.get("id", "?")
            for k in REQUIRED[kind]:
                if not r.get(k):
                    errors.append(f"{kind} {rid} : champ « {k} » manquant")
            if rid in seen:
                errors.append(f"{kind} {rid} : identifiant en double")
            seen.add(rid)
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
        out.append(f"<p class='phase'><b>{esc(', '.join(ph['niveaux']))}</b> : en vigueur "
                   f"{esc(_quand(_iso(ph['date']), today, 'à partir de', 'depuis'))}</p>")
    for ph in p.get("fin", []):
        out.append(f"<p class='phase'><b>{esc(', '.join(ph['niveaux']))}</b> : "
                   f"{esc(_quand(_iso(ph['date']), today, 'remplacé à', 'remplacé depuis'))}</p>")
    return "".join(out)


# --------------------------------------------------------------------------- briques HTML
def _inline(text: str) -> str:
    """Markdown sur une ligne, sans le paragraphe englobant."""
    h = md_html(text).strip()
    return h[3:-4] if h.startswith("<p>") and h.endswith("</p>") and h.count("<p>") == 1 else h


def _lien(url: str | None, label: str = "Lire le texte officiel") -> str:
    return f"<a href='{esc(url, quote=True)}' rel='noopener'>{esc(label)} ↗</a>" if url else ""


def _cycle_tag(c: int) -> str:
    return tag(CYCLES[c][0], f"cy{c}")


def _statut_tag(s: str) -> str:
    return tag(STATUTS[s], f"st-{s}")


def _ul(items) -> str:
    return "<ul>" + "".join(f"<li>{_inline(i)}</li>" for i in items) + "</ul>" if items else ""


def _footer() -> str:
    return f"<p class='warn'>{esc(SOURCES)}</p>"


def _write(path: Path, html_text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html_text, encoding="utf-8")


# --------------------------------------------------------------------------- activités d'enseignants
ACT_JS = """
<script>
(function(){
  var cyc=(location.hash.match(/^#c([123])$/)||[])[1]||'all', niv='', mat='', src='', nouv=false, q='';
  var cards=[].slice.call(document.querySelectorAll('.web')), count=document.getElementById('count');
  var empty=document.getElementById('empty'), nivSel=document.getElementById('niv');
  function has(list, v){ return (' '+list+' ').indexOf(' '+v+' ')>=0; }
  function apply(){
    var shown=0, nc=nivSel&&nivSel.value?nivSel.selectedOptions[0].dataset.c:'';
    cards.forEach(function(c){
      var ok=(cyc==='all'||has(c.dataset.cycles,cyc))&&(!niv||has(c.dataset.niv,niv)||(c.dataset.niv===''&&has(c.dataset.cycles,nc)))
        &&(!mat||c.dataset.mat.split('|').indexOf(mat)>=0)&&(!src||c.dataset.src===src)
        &&(!nouv||c.dataset.new==='1')&&(!q||c.dataset.q.indexOf(q)>=0);
      c.style.display=ok?'':'none'; if(ok) shown++;
    });
    if(count) count.textContent=shown+' activité'+(shown>1?'s':'');
    if(empty) empty.style.display=shown?'none':'';
    document.querySelectorAll('.tools button[data-c]').forEach(function(b){ b.classList.toggle('on', b.dataset.c===cyc); });
  }
  document.querySelectorAll('.tools button[data-c]').forEach(function(b){
    b.addEventListener('click',function(){
      cyc=b.dataset.c;
      if(nivSel&&nivSel.value&&cyc!=='all'&&nivSel.selectedOptions[0].dataset.c!==cyc){ nivSel.value=''; niv=''; }
      try{history.replaceState(null,'',cyc==='all'?location.pathname:'#c'+cyc);}catch(e){}
      apply();
    });
  });
  if(nivSel) nivSel.addEventListener('change',function(){
    niv=nivSel.value; var c=niv?nivSel.selectedOptions[0].dataset.c:''; if(c) cyc=c; apply();
  });
  function sel(id, fn){ var e=document.getElementById(id); if(e) e.addEventListener('change',function(){ fn(e); apply(); }); }
  sel('mat', function(e){ mat=e.value; });
  sel('src', function(e){ src=e.value; });
  var n=document.getElementById('nouv'); if(n) n.addEventListener('change',function(){ nouv=n.checked; apply(); });
  var s=document.getElementById('q'); if(s) s.addEventListener('input',function(){ q=s.value.trim().toLowerCase(); apply(); });
  apply();
})();
</script>
"""


def _is_new(it: dict, today: str) -> bool:
    n = days_until(it.get("trouve_le"), today)
    d = days_until(it.get("date") or it.get("trouve_le"), today)
    return n is not None and -NOUVEAU_JOURS <= n <= 0 and d is not None and d >= -30


def web_card(it: dict, today: str) -> str:
    niv = it.get("niveaux") or []
    tags = "".join(_cycle_tag(c) for c in it.get("cycles", []) if c in CYCLES)
    tags += tag(" · ".join(niv), "date") if niv else ""
    tags += "".join(tag(m) for m in it.get("matieres", []) if m != "Autre")
    if _is_new(it, today):
        tags = tag("Nouveau", "urgent") + tags
    q = " ".join([it["titre"], it.get("extrait", ""), it["source"], " ".join(it.get("matieres", []))]).lower()
    when = f"publié le {fr_date(it['date'])}" if it.get("date") else f"trouvé le {fr_date(it.get('trouve_le'))}"
    ext = f"<p>{esc(it['extrait'])}</p>" if it.get("extrait") else ""
    if not it.get("cycles"):
        tags += tag("Niveau non précisé")
    estime = " · cycle estimé d'après le site" if it.get("cycle_estime") and it.get("cycles") else ""
    return (f"<article class='card web' data-cycles='{' '.join(map(str, it.get('cycles', [])))}' "
            f"data-niv='{esc(' '.join(niv))}' data-mat='{esc('|'.join(it.get('matieres', [])), quote=True)}' "
            f"data-src='{esc(it['source'], quote=True)}' data-new='{1 if _is_new(it, today) else 0}' "
            f"data-q='{esc(q, quote=True)}'><div class='tags'>{tags}</div>"
            f"<h3><a href='{esc(it['lien'], quote=True)}' rel='noopener' target='_blank'>{esc(it['titre'])} ↗</a></h3>"
            f"<p class='muted'>Par <a href='{esc(it.get('site') or it['lien'], quote=True)}' rel='noopener' "
            f"target='_blank'>{esc(it['source'])}</a> · {esc(when)}{estime}</p>{ext}</article>")


def _couverture(items: list[dict]) -> str:
    """Tableau matières × cycles : combien d'activités ont été trouvées, pour repérer les manques."""
    mats = sorted({m for it in items for m in it.get("matieres", [])}, key=lambda m: (m == "Autre", m))
    head = "<tr><th>Matière</th>" + "".join(f"<td><b>{CYCLES[c][0]}</b></td>" for c in CYCLES) + "</tr>"
    rows = []
    for m in mats:
        cells = "".join(f"<td>{sum(1 for it in items if m in it.get('matieres', []) and c in it.get('cycles', []))}</td>"
                        for c in CYCLES)
        rows.append(f"<tr><th>{esc(m)}</th>{cells}</tr>")
    return f"<table class='mc'>{head}{''.join(rows)}</table>"


def page_activites(store: dict, today: str) -> str:
    items = store.get("items", [])
    status = store.get("sources", {})
    auto = store.get("sites_auto", [])
    nouveaux = sum(1 for it in items if _is_new(it, today))
    mats = sorted({m for it in items for m in it.get("matieres", [])}, key=lambda m: (m == "Autre", m))
    srcs = sorted({it["source"] for it in items})
    maj = f"Dernière recherche le {fr_date(store['maj'])}." if store.get("maj") else "Aucune recherche effectuée pour l'instant."
    body = [
        "<div class='hero'><p class='eyebrow'>Activités d'enseignants</p><h1>Des activités créées par des enseignants</h1>"
        "<p class='lead'>Chaque semaine, le site lit les publications de sites d'enseignants, en découvre de nouveaux, "
        "classe chaque activité par cycle, niveau et matière, et te la montre ici. Clique pour ouvrir l'activité sur le "
        f"site de son auteur. {esc(maj)}</p>",
        stats([(len(items), "activités trouvées"), (nouveaux, "nouvelles cette semaine", "hot" if nouveaux else ""),
               (len(status), "sites suivis"), (len(auto), "sites découverts automatiquement")]) + "</div>",
    ]
    if items:
        body.append(
            "<div class='tools'>" + "".join(
                f"<button data-c='{k}'>{t}</button>"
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
        body.append("<p id='empty' class='empty' style='display:none'>Aucune activité ne correspond à ces filtres.</p>")
        body.append(section("Répartition par matière et par cycle")
                    + "<p class='muted'>Nombre d'activités trouvées : utile pour repérer les domaines encore peu couverts. "
                      "Une activité peut compter dans plusieurs cases.</p>" + _couverture(items))
    else:
        body.append("<p class='empty'>Rien pour l'instant : la recherche se lance chaque lundi "
                    "(ou à la main avec <code>mettre-a-jour.ps1</code>).</p>")
    auto_names = {s["nom"]: s.get("ajoute_le") for s in auto}
    rows = "".join(
        f"<li><span class='t'>{esc(name)}</span><span class='s'>"
        f"{'découvert le ' + esc(fr_date(auto_names[name])) + ' · ' if name in auto_names else ''}"
        f"{esc(str(st.get('articles', 0)) + ' activité(s)') if st.get('ok') else 'flux indisponible cette semaine'}"
        f"</span></li>" for name, st in sorted(status.items()))
    body.append(section("Sites suivis", len(status))
                + "<p class='muted'>Le site part d'une liste de sites d'enseignants, puis en découvre de nouveaux tout seul "
                  "en suivant les liens qu'ils publient : un site n'est ajouté que s'il publie régulièrement des "
                  "activités pour l'école primaire. Le niveau et la matière sont devinés à partir du titre et des "
                  "catégories : en cas de doute, vérifie sur la page de l'auteur.</p>"
                + (f"<ul class='list plain'>{rows}</ul>" if rows else ""))
    body.append("<p class='warn'>Ces activités appartiennent à leurs auteurs : le site n'en affiche qu'un court extrait et "
                "renvoie vers leur page. Respecte les conditions d'utilisation de chaque site (usage en classe, "
                "pas de rediffusion).</p>")
    return page("Activités d'enseignants — Classe clé en main", "\n".join(body) + ACT_JS, top=topbar("", "act"))


# --------------------------------------------------------------------------- programmes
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


def _matrice(progs: list[dict], today: str) -> str:
    """« Ma classe aujourd'hui » : pour chaque niveau, les programmes qui s'appliquent à la date du jour."""
    rows = [("Maternelle", ["PS", "MS", "GS"])] + [(n, [n]) for n in NIVEAUX[3:]]
    tools = "<div class='tools'>" + "".join(f"<button data-n='{esc(lbl)}'>{esc(lbl)}</button>" for lbl, _ in rows) + "</div>"
    panes = []
    for lbl, nivs in rows:
        lines = []
        for p in progs:
            etat = next((e for e in (etat_niveau(p, n, today) for n in nivs) if e in ("bientot", "en-vigueur")), None)
            if not etat:
                continue
            note = ""
            ph = next((ph for ph in p.get("fin", []) if set(nivs) & set(ph["niveaux"])), None)
            if etat == "bientot" and ph:
                note = f" <span class='muted'>→ remplacé {esc(_quand(_iso(ph['date']), today, 'à', 'depuis'))}</span>"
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
            f"<div class='tags'>{''.join(_cycle_tag(c) for c in cycles)}{tag(p['discipline'])}{_statut_tag(st)}</div>"
            f"<h3>{esc(p['titre'])}</h3><p class='muted'>{meta}</p>{phases_html(p, today)}{remplace}"
            f"{md_html(p['resume'])}{f'<h4>À retenir</h4>{points}' if points else ''}{tip}"
            f"<p class='muted'>{_lien(p.get('lien'))}</p></article>")


def page_programmes(progs: list[dict], today: str) -> str:
    counts = {s: sum(1 for p in progs if statut_programme(p, today) == s) for s in STATUTS}
    body = [
        "<div class='hero'><p class='eyebrow'>Programmes scolaires</p><h1>Les programmes du premier degré</h1>"
        f"<p class='lead'>Ce qui s'applique dans chaque classe, avec un résumé de chaque programme. Plusieurs programmes "
        f"changent niveau par niveau entre 2025 et 2027 : vérifie le niveau avant de préparer. Situation au {fr_date(today)}.</p>",
        stats([(counts["en-vigueur"] + counts["bientot"], "programmes appliqués aujourd'hui"),
               (counts["bientot"], "bientôt remplacés", "hot" if counts["bientot"] else ""),
               (counts["a-venir"], "à venir"), (counts["abroge"], "abrogés")]) + "</div>",
        section("Ma classe aujourd'hui")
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
        body.append(section(f"{CYCLES[c][0]} · {CYCLES[c][1]}", len(live)))
        body += [programme_card(p, today) for p in live]
        if old:
            body.append(f"<details><summary>{len(old)} programme(s) abrogé(s)</summary>"
                        + "".join(programme_card(p, today) for p in old) + "</details>")
    body.append(_footer())
    return page("Programmes scolaires — Classe clé en main", "\n".join(body) + NIV_JS, top=topbar("", "prog"))


# --------------------------------------------------------------------------- circulaires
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


def texte_card(t: dict, today: str) -> str:
    st = statut_texte(t, today)
    effet, fin = _iso(t.get("effet")), _iso(t.get("fin"))
    dates = []
    if effet:
        approx = "prévu " if t.get("date_approx") else ""
        dates.append(tag(f"{approx}{'s’applique' if effet > today else 'en vigueur depuis'} le {fr_date(effet)}", "date"))
        if effet > today and (n := days_until(effet, today)) is not None:
            dates.append(tag(f"dans {n} jours" if n <= 60 else f"dans {round(n / 30.44)} mois"))
    if fin:
        dates.append(tag(f"{'fin prévue' if fin > today else 'fin'} le {fr_date(fin)}", "urgent" if st == "bientot" else ""))
    meta = " · ".join(esc(x) for x in (t.get("reference"), t.get("bo")) if x)
    motif = f"<p class='muted'><b>Pourquoi :</b> {esc(t['fin_motif'])}</p>" if t.get("fin_motif") and fin else ""
    remplace = f"<p class='muted'>Remplace : {esc(t['remplace'])}</p>" if t.get("remplace") else ""
    tip = f"<div class='tip'><b>Pour toi, remplaçant :</b> {_inline(t['pour_toi'])}</div>" if t.get("pour_toi") else ""
    verif = f"<p class='muted'>⚠ {esc(t['verif'])}</p>" if t.get("verif") else ""
    q = " ".join(str(x) for x in (t["titre"], t["reference"], t.get("bo"), t["theme"], t["resume"]) if x).lower()
    return (f"<article class='card txt st-{st}' data-theme='{esc(t['theme'], quote=True)}' data-q='{esc(q, quote=True)}'>"
            f"<div class='tags'>{tag(t['nature'], 'k-jo')}{tag(t['theme'])}{_statut_tag(st)}{''.join(dates)}</div>"
            f"<h3>{esc(t['titre'])}</h3><p class='muted'>{meta}</p>{motif}{remplace}{md_html(t['resume'])}{tip}{verif}"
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
        f"<p class='lead'>Les textes utiles à un enseignant remplaçant du premier degré dans le Haut-Rhin : "
        f"ceux qui s'appliquent, ceux qui vont bientôt être remplacés et ceux qui sont annoncés. Classement recalculé "
        f"automatiquement au {fr_date(today)}.</p>",
        stats([(len(by["en-vigueur"]), "en vigueur"), (len(by["bientot"]), "bientôt obsolètes", "hot" if by["bientot"] else ""),
               (len(by["a-venir"]), "à venir"), (len(by["abroge"]), "abrogés (archives)")]) + "</div>",
        "<div class='tools'>" + "<button data-t='all' class=on>Tous les thèmes</button>"
        + "".join(f"<button data-t='{esc(th, quote=True)}'>{esc(th)}</button>" for th in themes)
        + "<input id='q' type='search' placeholder='Rechercher : natation, sortie, brigade…' aria-label='Rechercher'></div>",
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
            body.append(f"<section class='st'>{section(STATUTS[s], len(rows))}<p class='muted'>{intro[s]}</p>"
                        f"<details><summary>Afficher les textes abrogés</summary>{cards}</details></section>")
        else:
            body.append(f"<section class='st' id='{s}'>{section(STATUTS[s], len(rows))}"
                        f"<p class='muted'>{intro[s]}</p>{cards}</section>")
    body.append("<p id='empty' class='empty' style='display:none'>Aucun texte ne correspond.</p>")
    body.append(_footer())
    return page("Circulaires — Classe clé en main", "\n".join(body) + TABS_JS, top=topbar("", "circ"))


# --------------------------------------------------------------------------- accueil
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


def _seances_accueil(seances: list[dict]) -> str:
    """Tuiles « Séances clé en main » de l'accueil : une par domaine, avec ses compétences travaillées."""
    import re

    from .decouverte import norm

    tiles = []
    for d in DOMAINES:
        group = [s for s in seances if s["domaine"] == d]
        if not group:
            continue
        comps = list(dict.fromkeys(c for c in COMPETENCES if any(s["competence_travaillee"] == c for s in group)))
        anchor = "d-" + re.sub(r"[^a-z0-9]+", "-", norm(d)).strip("-")
        tiles.append(f"<a class='tile' href='seances.html#{anchor}'><b>{esc(d)}</b>"
                     f"<span>{len(group)} séances · {esc(', '.join(comps))}</span></a>")
    return "<div class='grid3'>" + "".join(tiles) + "</div>"


def page_accueil(progs, textes, kit: dict, today: str, web: dict, seances: list[dict] | None = None) -> str:
    st_t = [statut_texte(t, today) for t in textes]
    items = web.get("items", [])
    nb_prog = sum(1 for p in progs if statut_programme(p, today) in ("en-vigueur", "bientot"))
    nb_new = sum(1 for it in items if _is_new(it, today))
    body = [
        "<div class='hero'><p class='eyebrow'>Enseignant remplaçant · premier degré · Haut-Rhin</p>"
        "<h1>Classe clé en main</h1>"
        "<p class='lead'>Des séances clé en main rangées par compétence travaillée, des activités créées par des "
        "enseignants, trouvées automatiquement sur leurs sites et classées par cycle, les programmes en vigueur résumés "
        f"et les circulaires à connaître. Mis à jour le {fr_date(today)}.</p>",
        stats([(len(items), "activités d'enseignants"), (nb_new, "nouvelles cette semaine", "hot" if nb_new else ""),
               (nb_prog, "programmes appliqués"), (st_t.count("en-vigueur"), "textes en vigueur"),
               (st_t.count("bientot"), "bientôt obsolètes"), (st_t.count("a-venir"), "textes à venir")]) + "</div>",
        section("Choisis ton cycle", None, "<a class='more' href='activites.html'>Toutes les activités →</a>"),
        "<div class='grid3'>" + "".join(
            f"<a class='tile cy{c}' href='activites.html#c{c}'><b>{CYCLES[c][0]}</b><span>{CYCLES[c][1]} · "
            f"{sum(1 for it in items if c in it.get('cycles', []))} activités</span></a>" for c in CYCLES) + "</div>",
    ]
    if seances:
        body.append(section("Séances clé en main, par compétence travaillée", len(seances),
                            "<a class='more' href='seances.html'>Toutes les séances →</a>") + _seances_accueil(seances))
    if items:
        body.append(section("Nouveau sur les sites d'enseignants", nb_new or None,
                            "<a class='more' href='activites.html'>Toutes les activités →</a>")
                    + "".join(web_card(it, today) for it in items[:6]))
    ev = prochaines_echeances(progs, textes, today)
    if ev:
        body.append(section("Ce qui change bientôt", None, "<a class='more' href='circulaires.html'>Tous les textes →</a>"))
        body.append("<ul class='list'>" + "".join(
            f"<li><a href='{href}'><span class='t'>{esc(label)}</span><span class='s'>{esc(fr_date(d))}</span></a></li>"
            for d, label, href in ev) + "</ul>")
    if kit.get("arrivee"):
        body.append(section("En arrivant dans une classe") + "<div class='card'><ul class='check'>" + "".join(
            f"<li>{_inline(x['texte'])}</li>" for x in kit["arrivee"]) + "</ul></div>")
    body.append(_footer())
    return page("Classe clé en main — enseignant remplaçant", "\n".join(body), top=topbar("", "home"))


# --------------------------------------------------------------------------- génération
def build(docs_dir: Path = DOCS, today: str | None = None, base: Path = CONTENUS, web_path: Path | None = None) -> dict:
    today = today or paris_today()
    progs, textes, kit = load_programmes(base), load_textes(base), load_kit(base)
    seances = load_seances(base)
    errors = check(progs, textes) + check_seances(seances, {p["id"] for p in progs})
    if errors:
        raise ValueError("Contenus invalides :\n- " + "\n- ".join(errors))
    web = load_web(web_path)
    for name in OBSOLETES:
        p = docs_dir / name
        if p.is_dir():
            shutil.rmtree(p)
        elif p.exists():
            p.unlink()
    items = web.get("items", [])
    _write(docs_dir / "index.html", page_accueil(progs, textes, kit, today, web, seances))
    _write(docs_dir / "seances.html", page_seances(seances, items, _footer()))
    fiches = docs_dir / "seances"
    if fiches.is_dir():
        shutil.rmtree(fiches)  # fiches des séances supprimées ou renommées
    titres = {p["id"]: p["titre"] for p in progs}
    for s in seances:
        _write(fiches / f"{s['id']}.html", page_fiche(s, items, titres, _footer()))
    _write(docs_dir / "activites.html", page_activites(web, today))
    _write(docs_dir / "programmes.html", page_programmes(progs, today))
    _write(docs_dir / "circulaires.html", page_circulaires(textes, today))
    return {"activites": len(items), "seances": len(seances), "programmes": len(progs), "textes": len(textes),
            "statuts": {s: sum(1 for t in textes if statut_texte(t, today) == s) for s in STATUTS}}


def main() -> None:
    print(json.dumps(build(), ensure_ascii=False))


if __name__ == "__main__":
    main()
