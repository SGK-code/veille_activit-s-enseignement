"""Génère le site « Classe clé en main » : accueil, activités d'enseignants, programmes et textes officiels.

- Activités : uniquement des activités créées et publiées par des enseignants sur leurs sites, trouvées
  automatiquement (voir ecole/decouverte.py) ; le site affiche un court extrait et renvoie vers l'auteur. Les
  30 premières sont dans la page, les autres sont chargées depuis docs/activites.json au fil de la lecture.
- Programmes et circulaires : contenus/*.toml. Leur statut (en vigueur, bientôt obsolète, à venir, abrogé)
  est recalculé à chaque génération à partir des dates, niveau par niveau quand le texte s'applique par étapes.

Usage : python -m ecole.site
"""
from __future__ import annotations

import json
import re
import shutil
import tomllib
from datetime import date, datetime
from pathlib import Path

from .decouverte import nettoyer_extrait, nettoyer_titre, norm
from .rendu import (FAVICON, SITE_URL, days_until, esc, fr_date, lexique, lien_ext, md_html, page, section, sigles,
                    stats, tag, topbar)

ROOT = Path(__file__).resolve().parent.parent
CONTENUS = ROOT / "contenus"
DOCS = ROOT / "docs"
BIENTOT = 365  # un texte qui cesse de s'appliquer dans moins d'un an est « bientôt obsolète »
NOUVEAU_JOURS = 7  # « nouveau » : publié dans les 7 derniers jours
PAGE_ACT = 30      # activités affichées d'un coup sur la page Activités

NIVEAUX = ["PS", "MS", "GS", "CP", "CE1", "CE2", "CM1", "CM2", "6e"]
CYCLE_DE = {"TPS": 1, "PS": 1, "MS": 1, "GS": 1, "CP": 2, "CE1": 2, "CE2": 2, "CM1": 3, "CM2": 3, "6e": 3}
CYCLES = {1: ("Cycle 1", "Maternelle · PS, MS, GS"), 2: ("Cycle 2", "CP, CE1, CE2"),
          3: ("Cycle 3", "CM1, CM2 (et 6e au collège)")}
STATUTS = {
    "en-vigueur": "En vigueur",
    "bientot": "Bientôt obsolète",
    "a-venir": "À venir",
    "abroge": "Abrogé / remplacé",
}
ETAT_NIVEAU = {"en-vigueur": "en vigueur", "bientot": "bientôt remplacé", "a-venir": "à venir", "abroge": "remplacé"}
ORDRE_ETATS = ["en-vigueur", "bientot", "a-venir", "abroge"]
SOURCES = ("Programmes et circulaires résumés à partir des textes publiés au Bulletin officiel, au Journal officiel et "
           "par la DSDEN du Haut-Rhin, avec un lien vers chaque texte. Les résumés ne remplacent pas les textes : "
           "vérifie toujours la version en vigueur.")
# pages produites par d'anciennes versions du site, supprimées à la génération
OBSOLETES = ["sur-le-web.html", "veille.html", "a-venir.html", "feed.xml", "activites", "rapports", "seances.html",
             "seances"]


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
    "programme": ("id", "titre", "cycle", "discipline", "reference", "application", "resume", "lien"),
    "texte": ("id", "titre", "nature", "reference", "theme", "resume"),
}


def check(progs: list[dict], textes: list[dict]) -> list[str]:
    """Liste les erreurs de saisie (champ manquant, identifiant en double, phase sans date, texte sans source…)."""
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
            fins = r.get("fin") if isinstance(r.get("fin"), list) else []  # texte : fin = une date
            for ph in r.get("application", []) + fins:
                if not ph.get("niveaux") or not _iso(ph.get("date")):
                    errors.append(f"{kind} {rid} : phase sans niveaux ou sans date")
            if kind == "texte" and not r.get("lien") and not r.get("sans_lien"):
                errors.append(f"texte {rid} : ni lien vers le texte officiel, ni explication « sans_lien »")
            if kind == "texte" and not r.get("effet") and not r.get("application"):
                errors.append(f"texte {rid} : date d'effet manquante")
    return errors


# --------------------------------------------------------------------------- statuts
def _fins(p: dict) -> list[dict]:
    """Phases de fin d'un programme (liste) ; pour un texte, « fin » est une simple date et ne compte pas ici."""
    return p["fin"] if isinstance(p.get("fin"), list) else []


def etat_niveau(p: dict, niveau: str, today: str) -> str | None:
    """État d'un programme ou d'un texte pour un niveau donné (None s'il ne vise pas ce niveau)."""
    start = next((_iso(ph["date"]) for ph in p.get("application", []) if niveau in ph["niveaux"]), None)
    if start is None:
        return None
    end = next((_iso(ph["date"]) for ph in _fins(p) if niveau in ph["niveaux"]), None)
    if start > today:
        return "a-venir"
    if end and end <= today:
        return "abroge"
    if end and (days_until(end, today) or 0) <= BIENTOT:
        return "bientot"
    return "en-vigueur"


def niveaux_de(p: dict) -> list[str]:
    nivs = {n for ph in p.get("application", []) for n in ph["niveaux"]}
    return [n for n in NIVEAUX if n in nivs] + sorted(nivs - set(NIVEAUX))


def etats_par_niveau(p: dict, today: str) -> list[tuple[str, list[str]]]:
    """[(état, [niveaux])] dans l'ordre : en vigueur, bientôt remplacé, à venir, remplacé."""
    par: dict[str, list[str]] = {}
    for n in niveaux_de(p):
        e = etat_niveau(p, n, today)
        if e:
            par.setdefault(e, []).append(n)
    return [(e, par[e]) for e in ORDRE_ETATS if e in par]


def statut_programme(p: dict, today: str) -> str:
    etats = {e for e, _ in etats_par_niveau(p, today)}
    for s in ("bientot", "en-vigueur", "a-venir"):
        if s in etats:
            return s
    return "abroge"


def statut_texte(t: dict, today: str) -> str:
    if t.get("application"):
        return statut_programme(t, today)
    effet, fin = _iso(t.get("effet")), _iso(t.get("fin"))
    if effet and effet > today:
        return "a-venir"
    if fin and fin <= today:
        return "abroge"
    if fin and (days_until(fin, today) or 0) <= BIENTOT:
        return "bientot"
    return "en-vigueur"


def _quand(iso: str, today: str, futur: str, passe: str) -> str:
    d = date.fromisoformat(iso)
    when = f"la rentrée {d.year}" if d.month in (8, 9) and d.day <= 5 else f"le {fr_date(iso)}"
    return f"{futur if iso > today else passe} {when}"


def phases_html(p: dict, today: str) -> str:
    out = []
    for ph in p.get("application", []):
        out.append(f"<p class='phase'><b>{esc(', '.join(ph['niveaux']))}</b> : en vigueur "
                   f"{esc(_quand(_iso(ph['date']), today, 'à partir de', 'depuis'))}</p>")
    for ph in _fins(p):
        out.append(f"<p class='phase'><b>{esc(', '.join(ph['niveaux']))}</b> : "
                   f"{esc(_quand(_iso(ph['date']), today, 'remplacé à', 'remplacé depuis'))}</p>")
    return "".join(out)


def etat_tags(p: dict, today: str) -> str:
    """Statut affiché : un seul si tous les niveaux sont dans le même état, sinon un par groupe de niveaux
    (« CP : remplacé », « CE1, CE2 : bientôt remplacé »)."""
    groupes = etats_par_niveau(p, today)
    if len(groupes) <= 1:
        return _statut_tag(statut_programme(p, today))
    return "".join(tag(f"{', '.join(nivs)} : {ETAT_NIVEAU[e]}", f"st-{e}") for e, nivs in groupes)


# --------------------------------------------------------------------------- briques HTML
def _inline(text: str) -> str:
    """Markdown sur une ligne, sans le paragraphe englobant."""
    h = md_html(text).strip()
    return h[3:-4] if h.startswith("<p>") and h.endswith("</p>") and h.count("<p>") == 1 else h


def _liens(r: dict) -> str:
    """Lien vers le texte officiel, liens complémentaires, ou raison de l'absence de lien."""
    if not r.get("lien"):
        return f"<p class='muted'>{esc(r.get('sans_lien', ''))}</p>" if r.get("sans_lien") else ""
    out = f"<p class='muted'>{lien_ext(r['lien'], 'Lire le texte officiel')}</p>"
    autres = r.get("autres_liens") or []
    if autres:
        out += "<p class='autres muted'>Voir aussi : " + " · ".join(lien_ext(a["url"], a["titre"]) for a in autres) + "</p>"
    return out


def _cycle_tag(c: int) -> str:
    return tag(CYCLES[c][0], f"cy{c}")


def _statut_tag(s: str) -> str:
    return tag(STATUTS[s], f"st-{s}")


def _ul(items) -> str:
    return "<ul>" + "".join(f"<li>{_inline(i)}</li>" for i in items) + "</ul>" if items else ""


def _footer() -> str:
    return f"<p class='warn'>{esc(SOURCES)}</p>"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _bouton(attr: str, val: str, label: str, on: bool = False) -> str:
    return (f"<button type='button' {attr}='{esc(val, quote=True)}' aria-pressed='{'true' if on else 'false'}'"
            f"{' class=on' if on else ''}>{esc(label)}</button>")


# --------------------------------------------------------------------------- activités d'enseignants
_SEP = re.compile(r"\s+[–—-]\s+|\s*•\s*|\s*\|\s*")
_NIV_SEUL = re.compile(r"^((ps|ms|gs|cp|ce1|ce2|cm1|cm2|cycle ?[123])[\s/,-]*)+$")
_VARIANTE = re.compile(r"^(lecon|lecons|exercices?|evaluations?|corrections?|corriges?|fiches?|cours|trace ecrite|"
                       r"affiches?|diaporamas?|jeux?|version \d+|niveau \d)$")


def _segments(titre: str) -> list[str]:
    return [s for s in _SEP.split(titre) if s.strip()]


def _base(titre: str) -> tuple[str, list[str]]:
    """Titre sans les morceaux « niveau » et « type de document » (« Compléter une égalité – CM1 – Leçon »)."""
    keep, drop = [], []
    for seg in _segments(titre):
        n = norm(seg).strip()
        (drop if _NIV_SEUL.match(n) or _VARIANTE.match(n) else keep).append(seg.strip())
    return " – ".join(keep), drop


def is_new(it: dict, today: str) -> bool:
    """Nouveau : publié dans les 7 derniers jours (et pas un vieil article republié)."""
    if it.get("republie"):
        return False
    d = days_until(it.get("date") or it.get("trouve_le"), today)
    return d is not None and -NOUVEAU_JOURS <= d <= 0


def cartes(items: list[dict], today: str) -> list[dict]:
    """Regroupe les variantes d'une même activité (Leçon, Exercices, Évaluation, niveaux) en une seule carte et
    prépare les données affichées. Les présentations génériques répétées par un site sont retirées."""
    repet: dict[tuple[str, str], int] = {}
    for it in items:
        x = nettoyer_extrait(it.get("extrait", ""), it["titre"])
        if x:
            repet[(it["source"], x)] = repet.get((it["source"], x), 0) + 1
    groupes: dict[tuple[str, str], list[dict]] = {}
    ordre: list[tuple[str, str]] = []
    for it in items:
        base, drop = _base(it["titre"])
        key = (it["source"], norm(base)) if drop and len(norm(base)) >= 8 else (it["source"], "#" + it.get("id", it["lien"]))
        if key not in groupes:
            groupes[key] = []
            ordre.append(key)
        groupes[key].append(it)
    out = []
    for key in ordre:
        g = groupes[key]
        first = g[0]
        x = ""
        for it in g:
            cand = nettoyer_extrait(it.get("extrait", ""), it["titre"])
            if cand and repet.get((it["source"], cand), 0) < 3:
                x = cand
                break
        niv = [n for n in NIVEAUX if any(n in it.get("niveaux", []) for it in g)]
        cyc = sorted({c for it in g for c in it.get("cycles", [])})
        mats = list(dict.fromkeys(m for it in g for m in it.get("matieres", [])))
        if len(mats) > 1 and "Autre" in mats:
            mats.remove("Autre")
        dates = [it.get("date") or it.get("trouve_le") or "" for it in g]
        d = max(dates)
        carte = {"t": nettoyer_titre(first["titre"] if len(g) == 1 else _base(first["titre"])[0]), "u": first["lien"],
                 "s": first["source"], "w": first.get("site") or first["lien"], "d": d,
                 "dl": (f"publié le {fr_date(d)}" if any(it.get("date") for it in g) else f"trouvé le {fr_date(d)}"),
                 "n": niv, "c": cyc, "m": mats, "x": x, "e": 1 if all(it.get("cycle_estime") for it in g) and cyc else 0,
                 "nw": 1 if any(is_new(it, today) for it in g) else 0, "r": 1 if any(it.get("republie") for it in g) else 0,
                 "k": 1 if any(it.get("courte") for it in g) else 0}
        if len(g) > 1:
            carte["v"] = [[" · ".join(_base(it["titre"])[1]) or "Version", it["lien"]] for it in g]
        out.append(carte)
    out.sort(key=lambda c: c["d"], reverse=True)
    return out


def carte_html(c: dict) -> str:
    """Carte d'une activité. Le même gabarit est reproduit en JavaScript (ACT_JS) pour les cartes chargées ensuite."""
    tags = tag("Nouveau", "urgent") if c["nw"] else ""
    tags += tag("Activité courte", "pop") if c.get("k") else ""
    tags += "".join(_cycle_tag(x) for x in c["c"] if x in CYCLES)
    tags += tag(" · ".join(c["n"]), "date") if c["n"] else ""
    tags += "".join(tag(m) for m in c["m"] if m != "Autre")
    if not c["c"]:
        tags += tag("Niveau non précisé")
    estime = " · cycle estimé d'après le site" if c["e"] else ""
    rep = " · ancien article republié" if c["r"] else ""
    var = ""
    if c.get("v"):
        var = "<p class='variants'>Versions : " + " · ".join(lien_ext(u, lbl) for lbl, u in c["v"]) + "</p>"
    ext = f"<p>{esc(c['x'])}</p>" if c["x"] else ""
    return (f"<article class='card web'><div class='tags'>{tags}</div>"
            f"<h3>{lien_ext(c['u'], c['t'])}</h3>"
            f"<p class='muted'>Par {lien_ext(c['w'], c['s'])} · {esc(c['dl'])}{estime}{rep}</p>{ext}{var}</article>")


ACT_JS = """
<script>
(function(){
  var PAGE=%d, data=null, shown=PAGE;
  var cyc=(location.hash.match(/^#c([0123])$/)||[])[1]||'all', niv='', mat='', src='', nouv=false, q='';
  var court=location.hash==='#courtes'; var kb=document.getElementById('court'); if(kb) kb.checked=court;
  var liste=document.getElementById('liste'), plus=document.getElementById('plus'), count=document.getElementById('count');
  var nivSel=document.getElementById('niv');
  var CYC={1:'Cycle 1',2:'Cycle 2',3:'Cycle 3'};
  function e(s){ return String(s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#x27;'}[c];}); }
  function sa(t){ return String(t).toLowerCase().normalize('NFD').replace(/[\\u0300-\\u036f]/g,''); }
  function tg(t,c){ return "<span class='tag "+(c||'')+"'>"+e(t)+"</span>"; }
  function ln(u,t){ return "<a href='"+e(u)+"' rel='noopener' target='_blank'>"+e(t)+" <span aria-hidden='true'>\\u2197</span><span class='sr-only'> (nouvel onglet)</span></a>"; }
  function card(c){
    var t=(c.nw?tg('Nouveau','urgent'):'')+(c.k?tg('Activit\\u00e9 courte','pop'):'');
    c.c.forEach(function(x){ t+=tg(CYC[x],'cy'+x); });
    if(c.n.length) t+=tg(c.n.join(' \\u00b7 '),'date');
    c.m.forEach(function(m){ if(m!=='Autre') t+=tg(m); });
    if(!c.c.length) t+=tg('Niveau non pr\\u00e9cis\\u00e9');
    var v=c.v?"<p class='variants'>Versions : "+c.v.map(function(x){return ln(x[1],x[0]);}).join(' \\u00b7 ')+'</p>':'';
    return "<article class='card web'><div class='tags'>"+t+"</div><h3>"+ln(c.u,c.t)+"</h3><p class='muted'>Par "+ln(c.w,c.s)
      +' \\u00b7 '+e(c.dl)+(c.e?" \\u00b7 cycle estim\\u00e9 d'apr\\u00e8s le site":'')+(c.r?' \\u00b7 ancien article republi\\u00e9':'')
      +'</p>'+(c.x?'<p>'+e(c.x)+'</p>':'')+v+'</article>';
  }
  function ok(c){
    var nc=nivSel&&nivSel.value?nivSel.selectedOptions[0].dataset.c:'';
    return (cyc==='all'||(cyc==='0'?!c.c.length:c.c.indexOf(+cyc)>=0))
      &&(!niv||c.n.indexOf(niv)>=0||(!c.n.length&&c.c.indexOf(+nc)>=0))
      &&(!mat||c.m.indexOf(mat)>=0)&&(!src||c.s===src)&&(!nouv||c.nw)&&(!court||c.k)
      &&(!q||q.split(/\\s+/).every(function(w){ return sa(c.t+' '+c.x+' '+c.s+' '+c.m.join(' ')+' '+c.n.join(' ')).indexOf(w)>=0; }));
  }
  function apply(reset){
    if(!data) return;
    if(reset) shown=PAGE;
    var res=data.filter(ok);
    liste.innerHTML=res.slice(0,shown).map(card).join('')||"<p class='empty'>Aucune activit\\u00e9 ne correspond \\u00e0 ces filtres.</p>";
    count.textContent=res.length+' activit\\u00e9'+(res.length>1?'s':'');
    plus.hidden=res.length<=shown;
    plus.textContent="Voir plus d'activit\\u00e9s ("+(res.length-Math.min(shown,res.length))+' restantes)';
    document.querySelectorAll('.tools button[data-c]').forEach(function(b){ var on=b.dataset.c===cyc; b.classList.toggle('on',on); b.setAttribute('aria-pressed',on?'true':'false'); });
  }
  document.querySelectorAll('.tools button[data-c]').forEach(function(b){
    b.addEventListener('click',function(){
      cyc=b.dataset.c;
      if(nivSel&&nivSel.value&&cyc!=='all'&&nivSel.selectedOptions[0].dataset.c!==cyc){ nivSel.value=''; niv=''; }
      try{history.replaceState(null,'',cyc==='all'?location.pathname:'#c'+cyc);}catch(err){}
      apply(true);
    });
  });
  if(nivSel) nivSel.addEventListener('change',function(){ niv=nivSel.value; var c=niv?nivSel.selectedOptions[0].dataset.c:''; if(c) cyc=c; apply(true); });
  function sel(id, fn){ var el=document.getElementById(id); if(el) el.addEventListener('change',function(){ fn(el); apply(true); }); }
  sel('mat', function(el){ mat=el.value; });
  sel('src', function(el){ src=el.value; });
  var n=document.getElementById('nouv'); if(n) n.addEventListener('change',function(){ nouv=n.checked; apply(true); });
  if(kb) kb.addEventListener('change',function(){ court=kb.checked; apply(true); });
  var s=document.getElementById('q'); if(s) s.addEventListener('input',function(){ q=sa(s.value.trim()); apply(true); });
  plus.addEventListener('click',function(){ shown+=PAGE; apply(false); });
  fetch('activites.json').then(function(r){ return r.json(); }).then(function(d){ data=d; apply(true); })
    .catch(function(){ plus.hidden=true; });
})();
</script>
"""


DIRECT_JS = """
<script>
(function(){
  // Recherche en direct : le navigateur interroge le moteur de recherche (WordPress) de chaque site suivi.
  var SITES=JSON.parse(document.getElementById('direct-sites').textContent||'[]');
  var form=document.getElementById('direct'), inp=document.getElementById('dq'), out=document.getElementById('dres'),
      st=document.getElementById('dstat'), top=document.getElementById('dsites'), web=document.getElementById('dweb');
  if(!form) return;
  var NIV=[['PS',/\\b(ps|petite section|tps)\\b/],['MS',/\\b(ms|moyenne section)\\b/],['GS',/\\b(gs|grande section)\\b/],
           ['CP',/\\bcp\\b/],['CE1',/\\bce1\\b/],['CE2',/\\bce2\\b/],['CM1',/\\bcm1\\b/],['CM2',/\\bcm2\\b/]];
  var tour=0;
  function e(s){ return String(s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#x27;'}[c];}); }
  function txt(h){ var d=new DOMParser().parseFromString('<body>'+(h||'')+'</body>','text/html'); return (d.body.textContent||'').replace(/\\s+/g,' ').trim(); }
  function court(t,n){ t=t.replace(/\\s*(Lire la suite|Continue reading|L.article .{0,200}est apparu en premier sur).*$/i,''); return t.length>n?t.slice(0,n).replace(/\\s+\\S*$/,'')+'\\u2026':t; }
  function niveaux(t){ var l=t.toLowerCase(); return NIV.filter(function(x){return x[1].test(l);}).map(function(x){return x[0];}); }
  function dl(d){ try{ return new Date(d).toLocaleDateString('fr-FR',{day:'numeric',month:'long',year:'numeric'}); }catch(err){ return ''; } }
  function ln(u,t){ return "<a href='"+e(u)+"' rel='noopener' target='_blank'>"+e(t)+" <span aria-hidden='true'>\\u2197</span><span class='sr-only'> (nouvel onglet)</span></a>"; }
  function card(r){
    var tags=r.n.map(function(n){return "<span class='tag date'>"+n+"</span>";}).join('')||"<span class='tag'>Niveau non pr\\u00e9cis\\u00e9</span>";
    return "<article class='card web'><div class='tags'><span class='tag pop'>En direct</span>"+tags+"</div><h3>"+ln(r.u,r.t)
      +"</h3><p class='muted'>Par "+ln(r.w,r.s)+' \\u00b7 '+e(dl(r.d))+'</p>'+(r.x?'<p>'+e(r.x)+'</p>':'')+'</article>';
  }
  // pertinence : les mots de la demande trouvés dans le titre comptent double
  function sa(t){ return t.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,''); }
  function score(t,x,mots){ var T=sa(t), X=sa(x), n=0; mots.forEach(function(m){ if(T.indexOf(m)>=0) n+=2; else if(X.indexOf(m)>=0) n+=1; }); return n; }
  function chercher(q){
    q=q.trim(); if(q.length<2){ st.textContent='Tape au moins deux lettres.'; return; }
    var moi=++tour, res=[], fini=0, parSite=[], mots=sa(q).split(/[^a-z0-9]+/).filter(function(m){ return m.length>2&&['les','des','une','pour','avec','dans','sur','aux','manière','maniere'].indexOf(m)<0; });
    out.innerHTML=''; top.innerHTML='';
    web.hidden=false;
    web.querySelector('a').href='https://duckduckgo.com/?q='+encodeURIComponent(q+' \\u00e9cole primaire activit\\u00e9 blog enseignant');
    st.textContent='Recherche de \\u00ab '+q+' \\u00bb sur '+SITES.length+' sites d\\u2019enseignants\\u2026';
    try{ history.replaceState(null,'','?q='+encodeURIComponent(q)+'&direct=1'+location.hash); }catch(err){}
    SITES.forEach(function(s){
      var ctl=window.AbortController?new AbortController():null, to=setTimeout(function(){ if(ctl) ctl.abort(); },12000);
      var url=s.site.replace(/\\/$/,'')+'/wp-json/wp/v2/posts?per_page=8&orderby=relevance&_fields=link,title,date,excerpt&search='+encodeURIComponent(q);
      fetch(url,ctl?{signal:ctl.signal}:{}).then(function(r){
        var tot=+(r.headers.get('X-WP-Total')||0);
        return r.ok?r.json().then(function(j){ return [j,tot]; }):[[],0];
      }).then(function(a){
        if(moi!==tour) return;
        var j=Array.isArray(a[0])?a[0]:[];
        j.forEach(function(p){
          var t=txt(p.title&&p.title.rendered);
          if(!t||/^(prot\\u00e9g\\u00e9|priv\\u00e9)\\s*:/i.test(t)) return;
          var x=court(txt(p.excerpt&&p.excerpt.rendered),220);
          res.push({t:t,u:p.link,d:p.date,x:x,s:s.nom,w:s.site,n:niveaux(t+' '+x),sc:score(t,x,mots)});
        });
        if(j.length) parSite.push([s.nom,a[1]||j.length]);
      }).catch(function(){}).then(function(){
        clearTimeout(to);
        if(moi!==tour) return;
        fini++;
        res.sort(function(a,b){ return b.sc-a.sc||(a.d<b.d?1:-1); });
        out.innerHTML=res.map(card).join('');
        parSite.sort(function(a,b){ return b[1]-a[1]; });
        top.innerHTML=parSite.length?'Sites qui en parlent le plus : '+parSite.slice(0,8).map(function(x){return e(x[0])+' ('+x[1]+')';}).join(' \\u00b7 '):'';
        st.textContent=(fini<SITES.length?'Recherche en cours ('+fini+'/'+SITES.length+' sites)\\u2026 ':'Recherche termin\\u00e9e : ')
          +res.length+' r\\u00e9sultat'+(res.length>1?'s':'')+(fini<SITES.length?'':' sur '+parSite.length+' site'+(parSite.length>1?'s':''))+'.'
          +(fini===SITES.length&&!res.length?' Essaie un autre mot, ou cherche sur tout le web ci-dessous.':'');
      });
    });
  }
  form.addEventListener('submit',function(ev){ ev.preventDefault(); chercher(inp.value); });
  // ce qui est tapé dans « Rechercher » (filtre des activités ci-dessous) est repris ici, tant qu'on n'a rien tapé
  var ql=document.getElementById('q');
  inp.addEventListener('input',function(){ inp.dataset.tape='1'; });
  if(ql) ql.addEventListener('input',function(){ if(!inp.dataset.tape) inp.value=ql.value; });
  var p=new URLSearchParams(location.search), q0=p.get('q');
  if(q0){ inp.value=q0; var qs=document.getElementById('q'); if(qs){ qs.value=q0; qs.dispatchEvent(new Event('input')); }
          if(p.get('direct')==='1') chercher(q0); }
})();
</script>
"""


def _couverture(cs: list[dict]) -> str:
    """Tableau matières × cycles : combien d'activités ont été trouvées, pour repérer les manques."""
    mats = sorted({m for c in cs for m in c["m"]}, key=lambda m: (m == "Autre", m))
    head = ("<thead><tr><th scope='col'>Matière</th>" + "".join(f"<th scope='col'>{CYCLES[c][0]}</th>" for c in CYCLES)
            + "<th scope='col'>Non classées</th></tr></thead>")
    rows = []
    for m in mats:
        cells = "".join(f"<td>{sum(1 for c in cs if m in c['m'] and k in c['c'])}</td>" for k in CYCLES)
        cells += f"<td>{sum(1 for c in cs if m in c['m'] and not c['c'])}</td>"
        rows.append(f"<tr><th scope='row'>{esc(m)}</th>{cells}</tr>")
    return f"<table class='mc'>{head}<tbody>{''.join(rows)}</tbody></table>"


def sites_suivis(store: dict) -> list[str]:
    """Sites suivis : ceux lus cette semaine et ceux qui ont des activités enregistrées (même liste partout)."""
    return sorted(set(store.get("sources", {})) | {it["source"] for it in store.get("items", [])}, key=str.lower)


def par_cycle(cs: list[dict]) -> dict:
    """Nombre d'activités par cycle, plus les non classées (sans cycle)."""
    out = {c: sum(1 for x in cs if c in x["c"]) for c in CYCLES}
    out[0] = sum(1 for x in cs if not x["c"])
    return out


def _bloc_direct(store: dict) -> str:
    """Formulaire de recherche en direct sur les sites d'enseignants (moteur de recherche de chaque site)."""
    sites = store.get("recherche_directe") or []
    if not sites:
        return ""
    data = json.dumps([{"nom": s["nom"], "site": s["site"]} for s in sites], ensure_ascii=False).replace("</", "<\\/")
    return (
        section("Chercher en direct sur les sites d'enseignants")
        + "<div class='card direct'><p class='muted'>Tu ne trouves pas ce qu'il te faut ci-dessous ? Pose ta question : le "
          f"site interroge tout de suite le moteur de recherche de {len(sites)} sites d'enseignants et te montre leurs "
          "articles, même anciens. Ces résultats ne sont pas triés par le site : vérifie le niveau sur la page de "
          "l'auteur.</p>"
        + "<form id='direct' class='tools' role='search'>"
          "<label class='sr-only' for='dq'>Activité à chercher en direct</label>"
          "<input id='dq' type='search' placeholder='Par exemple : à la manière de Kandinsky, fractions CM1, hiver maternelle' "
          "autocomplete='off' required minlength='2'>"
          "<button type='submit' class='on'>Chercher en direct</button></form>"
        + "<p id='dstat' class='muted' role='status' aria-live='polite'></p>"
        + "<p id='dsites' class='muted'></p>"
        + "<p id='dweb' class='muted' hidden>Pas assez de résultats ? <a href='https://duckduckgo.com/' rel='noopener' "
          "target='_blank'>Chercher d'autres sites d'enseignants sur tout le web <span aria-hidden='true'>↗</span>"
          "<span class='sr-only'> (nouvel onglet)</span></a></p>"
        + "<div id='dres'></div>"
        + "<noscript><p class='muted'>La recherche en direct demande JavaScript.</p></noscript></div>"
        + f"<script id='direct-sites' type='application/json'>{data}</script>"
    )


def page_activites(store: dict, cs: list[dict], today: str) -> str:
    status = store.get("sources", {})
    auto = store.get("sites_auto", [])
    sites = sites_suivis(store)
    nouveaux = sum(c["nw"] for c in cs)
    courtes = sum(c.get("k", 0) for c in cs)
    mats = sorted({m for c in cs for m in c["m"]}, key=lambda m: (m == "Autre", m))
    pc = par_cycle(cs)
    maj = f"Dernière recherche le {fr_date(store['maj'])}." if store.get("maj") else "Aucune recherche effectuée pour l'instant."
    body = [
        "<div class='hero'><p class='eyebrow'>Activités d'enseignants</p><h1>Des activités créées par des enseignants</h1>"
        "<p class='lead'>Chaque semaine, le site lit les publications de sites d'enseignants, en découvre de nouveaux, "
        "classe chaque activité par cycle, niveau et matière, et te la montre ici. Clique pour ouvrir l'activité sur le "
        f"site de son auteur. {esc(maj)}</p>",
        stats([(len(cs), "activités"), (nouveaux, "publiées ces 7 derniers jours", "hot" if nouveaux else ""),
               (courtes, "activités courtes (remplacement court)"), (len(sites), "sites suivis"),
               (len(auto), "sites découverts automatiquement")]) + "</div>",
    ]
    if cs:
        body.append(
            "<div class='tools' role='group' aria-label='Filtrer les activités'>"
            + _bouton("data-c", "all", "Tous les cycles", True)
            + "".join(_bouton("data-c", str(c), CYCLES[c][0]) for c in CYCLES)
            + _bouton("data-c", "0", f"Non classées ({pc[0]})")
            + "<select id='niv' aria-label='Niveau'><option value=''>Tous les niveaux</option>"
            + "".join(f"<option value='{n}' data-c='{CYCLE_DE[n]}'>{n}</option>" for n in NIVEAUX[:-1]) + "</select>"
            + "<select id='mat' aria-label='Matière'><option value=''>Toutes les matières</option>"
            + "".join(f"<option value='{esc(m, quote=True)}'>{esc(m)}</option>" for m in mats) + "</select>"
            + f"<select id='src' aria-label='Site'><option value=''>Tous les sites ({len(sites)})</option>"
            + "".join(f"<option value='{esc(s, quote=True)}'>{esc(s)}</option>" for s in sites) + "</select>"
            + "<label class='muted'><input id='court' type='checkbox'> Activités courtes seulement</label>"
            + "<label class='muted'><input id='nouv' type='checkbox'> Publiées ces 7 derniers jours</label>"
            + "<input id='q' type='search' placeholder='Rechercher : fluence, Noël, fractions…' aria-label='Rechercher'>"
            + f"<span id='count' class='muted' role='status' aria-live='polite'>{len(cs)} activités</span></div>")
        body.append(_bloc_direct(store))
        body.append(section("Les activités", None)
                    + f"<div id='liste'>{''.join(carte_html(c) for c in cs[:PAGE_ACT])}</div>"
                    + f"<button type='button' id='plus' class='btn ghost plus'>Voir plus d'activités "
                      f"({max(0, len(cs) - PAGE_ACT)} restantes)</button>"
                    + "<noscript><p class='muted'>Les filtres et la suite de la liste demandent JavaScript : seules les "
                      f"{PAGE_ACT} activités les plus récentes sont affichées.</p></noscript>")
        body.append(section("Répartition par matière et par cycle")
                    + "<p class='muted'>Nombre d'activités trouvées : utile pour repérer les domaines encore peu couverts. "
                      "Une activité peut compter dans plusieurs matières et plusieurs cycles ; « non classées » = aucun "
                      "niveau reconnu.</p>" + _couverture(cs))
    else:
        body.append("<p class='empty'>Rien pour l'instant : la recherche se lance chaque lundi.</p>")
    auto_names = {s["nom"]: s.get("ajoute_le") for s in auto}
    nb = {}
    for c in cs:
        nb[c["s"]] = nb.get(c["s"], 0) + 1
    rows = "".join(
        f"<li><span class='t'>{esc(name)}</span><span class='s'>"
        f"{'découvert le ' + esc(fr_date(auto_names[name])) + ' · ' if name in auto_names else ''}"
        f"{nb.get(name, 0)} activité(s)"
        f"{'' if status.get(name, {}).get('ok', True) else ' · flux indisponible cette semaine'}"
        f"</span></li>" for name in sites)
    body.append(section("Sites suivis", len(sites))
                + "<p class='muted'>Le site part d'une liste de sites d'enseignants, puis en découvre de nouveaux tout seul "
                  "en suivant les liens qu'ils publient : un site n'est ajouté que s'il publie régulièrement des "
                  "activités pour l'école primaire. Le niveau et la matière sont devinés à partir du titre et des "
                  "catégories : en cas de doute, vérifie sur la page de l'auteur. « Activité courte » signale un rituel, "
                  "un jeu, une énigme, un défi, du calcul mental ou une dictée, utiles pour un remplacement court. "
                  "Les articles protégés par mot de "
                  "passe, les actualités des blogs et les pages commerciales sont écartés.</p>"
                + f"<ul class='list plain'>{rows}</ul>")
    body.append("<p class='warn'>Ces activités appartiennent à leurs auteurs : le site n'en affiche qu'un court extrait et "
                "renvoie vers leur page. Respecte les conditions d'utilisation de chaque site (usage en classe, "
                "pas de rediffusion).</p>")
    js = ACT_JS % PAGE_ACT + (DIRECT_JS if store.get("recherche_directe") else "")
    return page("Activités d'enseignants — Classe clé en main", "\n".join(body) + js,
                top=topbar("", "act"), chemin="activites.html",
                description=f"{len(cs)} activités publiées par des enseignants sur {len(sites)} sites, classées par cycle, "
                            "niveau et matière, avec un lien vers chaque auteur.")


# --------------------------------------------------------------------------- programmes
NIV_JS = """
<script>
(function(){
  var btns=[].slice.call(document.querySelectorAll('.tools button[data-n]')), panes=[].slice.call(document.querySelectorAll('.mc-pane'));
  function show(n){
    btns.forEach(function(b){ var on=b.dataset.n===n; b.classList.toggle('on',on); b.setAttribute('aria-pressed',on?'true':'false'); });
    panes.forEach(function(p){ p.hidden=p.dataset.n!==n; });
    try{ localStorage.setItem('classe-niveau', n); }catch(e){}
  }
  btns.forEach(function(b){ b.addEventListener('click', function(){ show(b.dataset.n); }); });
  var saved=null; try{ saved=localStorage.getItem('classe-niveau'); }catch(e){}
  var hit=btns.filter(function(b){ return saved && (' '+b.dataset.n+' ').indexOf(' '+saved+' ')>=0; })[0];
  show(hit?hit.dataset.n:(btns[0]&&btns[0].dataset.n));
})();
</script>
"""


def matrice(progs: list[dict], today: str) -> list[tuple[list[str], list[dict]]]:
    """« Ma classe aujourd'hui » : pour chaque niveau, les programmes à suivre ; les niveaux consécutifs qui ont
    exactement les mêmes programmes sont regroupés."""
    rows = [(["PS", "MS", "GS"], ["PS", "MS", "GS"])] + [([n], [n]) for n in NIVEAUX[3:8]]
    out: list[tuple[list[str], list[dict]]] = []
    for labels, nivs in rows:
        lst = []
        for p in progs:
            etat = next((e for e in (etat_niveau(p, n, today) for n in nivs) if e in ("bientot", "en-vigueur")), None)
            if etat:
                lst.append((p, etat))
        lst.sort(key=lambda x: x[0]["discipline"])
        key = [(p["id"], e) for p, e in lst]
        if out and [(p["id"], e) for p, e in out[-1][1]] == key and labels != ["PS", "MS", "GS"] \
                and out[-1][0] != ["PS", "MS", "GS"]:
            out[-1][0].extend(labels)
        else:
            out.append((list(labels), lst))
    return out


def programmes_appliques(progs: list[dict], today: str) -> list[str]:
    """Identifiants des programmes appliqués aujourd'hui dans au moins un niveau (ceux du tableau « Ma classe »)."""
    return sorted({p["id"] for _, lst in matrice(progs, today) for p, _ in lst})


def _matrice_html(progs: list[dict], today: str) -> str:
    groupes = matrice(progs, today)

    def nom(labels: list[str]) -> str:
        return "Maternelle" if labels == ["PS", "MS", "GS"] else " · ".join(labels)

    tools = ("<div class='tools' role='group' aria-label='Choisir le niveau'>"
             + "".join(_bouton("data-n", " ".join(lb), nom(lb)) for lb, _ in groupes) + "</div>")
    panes = []
    for labels, lst in groupes:
        titre = ("Maternelle (PS, MS, GS)" if labels == ["PS", "MS", "GS"]
                 else " et ".join([", ".join(labels[:-1]), labels[-1]]) if len(labels) > 1 else labels[0])
        lines = []
        for p, etat in lst:
            note = ""
            ph = next((ph for ph in p.get("fin", []) if set(labels) & set(ph["niveaux"])), None)
            if etat == "bientot" and ph:
                note = f" <span class='muted'>→ remplacé {esc(_quand(_iso(ph['date']), today, 'à', 'depuis'))}</span>"
            lines.append(f"<tr data-prog='{p['id']}'><th scope='row'>{esc(p['discipline'])}</th><td><a href='#{p['id']}'>"
                         f"{esc(p['titre'])}</a> {_statut_tag(etat)}{note}</td></tr>")
        panes.append(f"<div class='mc-pane' data-n='{' '.join(labels)}'><h3>Programmes à suivre aujourd'hui : "
                     f"{esc(titre)}</h3><table class='mc'>{''.join(lines)}</table></div>")
    return tools + "".join(panes)


def programme_card(p: dict, today: str) -> str:
    st = statut_programme(p, today)
    meta = " · ".join(esc(x) for x in (p.get("reference"), p.get("bo")) if x)
    points = _ul(p.get("points"))
    remplace = f"<p class='muted'>Remplace : {esc(p['remplace'])}</p>" if p.get("remplace") else ""
    tip = f"<div class='tip'><b>En remplacement :</b> {_inline(p['pour_toi'])}</div>" if p.get("pour_toi") else ""
    cycles = p["cycle"] if isinstance(p["cycle"], list) else [p["cycle"]]
    return (f"<article class='card prog st-{st}' id='{p['id']}'>"
            f"<div class='tags'>{''.join(_cycle_tag(c) for c in cycles)}{tag(p['discipline'])}{etat_tags(p, today)}</div>"
            f"<h3>{esc(p['titre'])}</h3><p class='muted'>{meta}</p>{phases_html(p, today)}{remplace}"
            f"{md_html(p['resume'])}{f'<h4>À retenir</h4>{points}' if points else ''}{tip}{_liens(p)}</article>")


def page_programmes(progs: list[dict], today: str) -> str:
    appliques = programmes_appliques(progs, today)
    counts = {s: sum(1 for p in progs if statut_programme(p, today) == s) for s in STATUTS}
    body = [
        "<div class='hero'><p class='eyebrow'>Programmes scolaires</p><h1>Les programmes du premier degré</h1>"
        f"<p class='lead'>Ce qui s'applique dans chaque classe, avec un résumé de chaque programme. Plusieurs programmes "
        f"changent niveau par niveau entre 2025 et 2027 : vérifie le niveau avant de préparer. Situation au {fr_date(today)}.</p>",
        stats([(len(appliques), "programmes appliqués aujourd'hui (au moins un niveau)"),
               (counts["bientot"], "bientôt remplacés dans un niveau", "hot" if counts["bientot"] else ""),
               (counts["a-venir"], "à venir"), (counts["abroge"], "remplacés partout")]) + "</div>",
        section("Ma classe aujourd'hui")
        + "<p class='muted'>Choisis le niveau de la classe où tu remplaces : voici les programmes à suivre aujourd'hui. "
          "Les niveaux qui suivent exactement les mêmes programmes sont regroupés.</p>"
        + _matrice_html(progs, today),
    ]

    def bloc(titre: str, group: list[dict]) -> None:
        group = sorted(group, key=lambda p: (ORDRE_ETATS.index(statut_programme(p, today)), p["discipline"]))
        live = [p for p in group if statut_programme(p, today) != "abroge"]
        old = [p for p in group if statut_programme(p, today) == "abroge"]
        body.append(section(titre, len(live)))
        body.extend(programme_card(p, today) for p in live)
        if old:
            body.append(f"<details><summary>{len(old)} programme(s) remplacé(s) partout</summary>"
                        + "".join(programme_card(p, today) for p in old) + "</details>")

    for c in CYCLES:
        group = [p for p in progs if not isinstance(p["cycle"], list) and p["cycle"] == c]
        if group:
            bloc(f"{CYCLES[c][0]} · {CYCLES[c][1]}", group)
    communs = [p for p in progs if isinstance(p["cycle"], list)]
    if communs:
        bloc("Communs à plusieurs cycles", communs)
    body.append(_footer())
    text = "\n".join(body)
    return page("Programmes scolaires — Classe clé en main", sigles(text) + lexique(re.sub(r"<[^>]+>", " ", text)) + NIV_JS,
                top=topbar("", "prog"), chemin="programmes.html",
                description="Les programmes du premier degré en vigueur, niveau par niveau, avec un résumé et un lien vers "
                            "chaque arrêté officiel.")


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
      c.hidden=!ok; if(ok) shown++;
    });
    secs.forEach(function(s){
      var n=s.querySelectorAll('.txt:not([hidden])').length;
      s.hidden=!n; var b=s.querySelector('h2 .count'); if(b) b.textContent=n;
    });
    if(empty) empty.hidden=shown>0;
  }
  document.querySelectorAll('.tools button[data-t]').forEach(function(b){
    b.addEventListener('click',function(){
      document.querySelectorAll('.tools button[data-t]').forEach(function(x){x.classList.remove('on'); x.setAttribute('aria-pressed','false');});
      b.classList.add('on'); b.setAttribute('aria-pressed','true'); theme=b.dataset.t; apply();
    });
  });
  var s=document.getElementById('q');
  if(s) s.addEventListener('input',function(){ q=s.value.trim().toLowerCase(); apply(); });
})();
</script>
"""


def _etapes_html(t: dict, today: str) -> str:
    rows = []
    for e in t.get("etapes", []):
        debut, fin = _iso(e.get("debut")), _iso(e.get("fin") or e.get("debut"))
        etat = ("terminé", "st-abroge") if fin < today else ("en cours", "st-en-vigueur") if debut <= today else ("à venir", "st-a-venir")
        quand = f"du {fr_date(debut)} au {fr_date(fin)}" if fin != debut else f"le {fr_date(debut)}"
        rows.append(f"<li>{tag(etat[0], etat[1])} <b>{esc(quand)}</b> : {esc(e['texte'])}</li>")
    return f"<h4>Calendrier</h4><ul class='etapes'>{''.join(rows)}</ul>" if rows else ""


def texte_card(t: dict, today: str) -> str:
    st = statut_texte(t, today)
    effet, fin = _iso(t.get("effet")), _iso(t.get("fin"))
    dates = []
    if t.get("application"):
        statut = etat_tags(t, today)
    else:
        statut = _statut_tag(st)
        if effet:
            if effet > today:
                prevu = " (date prévisionnelle)" if t.get("date_approx") else ""
                dates.append(tag(f"s'appliquera le {fr_date(effet)}{prevu}", "date"))
                if (n := days_until(effet, today)) is not None:
                    dates.append(tag(f"dans {n} jours" if n <= 60 else f"dans {round(n / 30.44)} mois"))
            else:
                dates.append(tag(f"en vigueur depuis le {fr_date(effet)}", "date"))
    if fin:
        dates.append(tag(f"{'fin prévue le' if fin > today else 'abrogé le'} {fr_date(fin)}", "urgent" if st == "bientot" else ""))
    meta = " · ".join(esc(x) for x in (t.get("reference"), t.get("bo")) if x)
    motif = f"<p class='muted'><b>Pourquoi :</b> {esc(t['fin_motif'])}</p>" if t.get("fin_motif") and fin else ""
    remplace = f"<p class='muted'>Remplace : {esc(t['remplace'])}</p>" if t.get("remplace") else ""
    tip = f"<div class='tip'><b>Pour toi, remplaçant :</b> {_inline(t['pour_toi'])}</div>" if t.get("pour_toi") else ""
    verif = f"<p class='muted'>⚠ {esc(t['verif'])}</p>" if t.get("verif") else ""
    q = " ".join(str(x) for x in (t["titre"], t["reference"], t.get("bo"), t["theme"], t["resume"]) if x).lower()
    return (f"<article class='card txt st-{st}' data-theme='{esc(t['theme'], quote=True)}' data-q='{esc(q, quote=True)}'>"
            f"<div class='tags'>{tag(t['nature'], 'k-jo')}{tag(t['theme'])}{statut}{''.join(dates)}</div>"
            f"<h3>{esc(t['titre'])}</h3><p class='muted'>{meta}</p>{phases_html(t, today)}{motif}{remplace}"
            f"{md_html(t['resume'])}{_etapes_html(t, today)}{tip}{verif}{_liens(t)}</article>")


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
        f"ceux qui s'appliquent, ceux qui vont bientôt être remplacés et ceux qui sont annoncés, avec un lien vers chaque "
        f"texte officiel. Classement recalculé automatiquement au {fr_date(today)}.</p>",
        stats([(len(by["en-vigueur"]), "en vigueur"), (len(by["bientot"]), "bientôt obsolètes", "hot" if by["bientot"] else ""),
               (len(by["a-venir"]), "à venir"), (len(by["abroge"]), "abrogés (archives)")]) + "</div>",
        "<div class='tools' role='group' aria-label='Filtrer par thème'>" + _bouton("data-t", "all", "Tous les thèmes", True)
        + "".join(_bouton("data-t", th, th) for th in themes)
        + "<input id='q' type='search' placeholder='Rechercher : natation, sortie, brigade…' aria-label='Rechercher'></div>",
        "<p id='empty' class='empty' role='status' hidden>Aucun texte ne correspond à cette recherche.</p>",
    ]
    intro = {
        "en-vigueur": "Textes applicables aujourd'hui (au moins pour un niveau, quand ils s'appliquent par étapes).",
        "bientot": "Encore applicables, mais leur remplacement est daté (moins d'un an).",
        "a-venir": "Publiés ou annoncés, pas encore applicables.",
        "abroge": "Textes remplacés : utile pour repérer une consigne périmée encore affichée dans une école.",
    }
    for s in ORDRE_ETATS:
        rows = by[s]
        if not rows:
            continue
        cards = "".join(texte_card(t, today) for t in rows)
        if s == "abroge":
            body.append(f"<section class='st' id='{s}'>{section(STATUTS[s], len(rows))}<p class='muted'>{intro[s]}</p>"
                        f"<details><summary>Afficher les textes abrogés</summary>{cards}</details></section>")
        else:
            body.append(f"<section class='st' id='{s}'>{section(STATUTS[s], len(rows))}"
                        f"<p class='muted'>{intro[s]}</p>{cards}</section>")
    body.append(_footer())
    text = "\n".join(body)
    return page("Circulaires — Classe clé en main", sigles(text) + lexique(re.sub(r"<[^>]+>", " ", text)) + TABS_JS,
                top=topbar("", "circ"), chemin="circulaires.html",
                description="Circulaires et textes officiels utiles à un remplaçant du premier degré : en vigueur, "
                            "bientôt obsolètes, à venir et abrogés, avec le lien vers chaque texte.")


# --------------------------------------------------------------------------- accueil
def prochaines_echeances(progs: list[dict], textes: list[dict], today: str, limit: int = 6) -> list[tuple[str, str, str]]:
    """(date, libellé, lien) des prochains changements, programmes et textes confondus."""
    ev = []
    for t in textes:
        effet, fin = _iso(t.get("effet")), _iso(t.get("fin"))
        if t.get("application"):
            for ph in t["application"]:
                d = _iso(ph["date"])
                if d > today:
                    ev.append((d, f"{t['titre']} : {', '.join(ph['niveaux'])}", "circulaires.html#en-vigueur"))
        elif effet and effet > today:
            ev.append((effet, f"{t['titre']}{' (date prévisionnelle)' if t.get('date_approx') else ''}",
                       "circulaires.html#a-venir"))
        elif fin and today < fin and (days_until(fin, today) or 0) <= BIENTOT:
            ev.append((fin, f"Fin : {t['titre']}", "circulaires.html#bientot"))
        for e in t.get("etapes", []):
            d = _iso(e.get("debut"))
            if d and d > today:
                ev.append((d, e["texte"], "circulaires.html#en-vigueur"))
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


def page_accueil(progs, textes, kit: dict, today: str, web: dict, cs: list[dict]) -> str:
    st_t = [statut_texte(t, today) for t in textes]
    nb_prog = len(programmes_appliques(progs, today))
    nb_new = sum(c["nw"] for c in cs)
    pc = par_cycle(cs)
    tiles = [f"<a class='tile cy{c}' href='activites.html#c{c}'><b>{CYCLES[c][0]}</b><span>{CYCLES[c][1]} · "
             f"{pc[c]} activités</span></a>" for c in CYCLES]
    tiles.append(f"<a class='tile cy0' href='activites.html#c0'><b>Non classées</b><span>Niveau non reconnu · "
                 f"{pc[0]} activités</span></a>")
    body = [
        "<div class='hero'><p class='eyebrow'>Enseignant remplaçant · premier degré · Haut-Rhin</p>"
        "<h1>Classe clé en main</h1>"
        "<p class='lead'>Des activités créées par des enseignants, trouvées automatiquement sur leurs sites et classées par "
        f"cycle, les programmes en vigueur résumés et les circulaires à connaître. Mis à jour le {fr_date(today)}.</p>",
        stats([(len(cs), "activités d'enseignants"), (nb_new, "publiées ces 7 derniers jours", "hot" if nb_new else ""),
               (nb_prog, "programmes appliqués"), (st_t.count("en-vigueur"), "textes en vigueur"),
               (st_t.count("bientot"), "bientôt obsolètes"), (st_t.count("a-venir"), "textes à venir")]) + "</div>",
        section("Choisis ton cycle", None, "<a class='more' href='activites.html'>Toutes les activités →</a>"),
        "<div class='grid3'>" + "".join(tiles) + "</div>",
        "<form class='tools' action='activites.html' method='get' role='search'>"
        "<label class='sr-only' for='hq'>Chercher une activité</label>"
        "<input id='hq' name='q' type='search' placeholder='Chercher une activité : arts visuels Noël, fractions CM1…' "
        "required minlength='2'><input type='hidden' name='direct' value='1'>"
        "<button type='submit' class='on'>Chercher</button></form>",
        f"<p><a class='btn' href='activites.html#courtes'>Remplacement court : {sum(c.get('k', 0) for c in cs)} activités "
        "courtes (rituels, jeux, énigmes, calcul mental, dictées)</a></p>",
        "<p class='muted'>Une activité peut viser plusieurs cycles : elle compte alors dans chacun d'eux. Les activités "
        "« non classées » sont celles dont le site n'indique aucun niveau.</p>",
    ]
    if cs:
        body.append(section("Nouveau sur les sites d'enseignants", nb_new or None,
                            "<a class='more' href='activites.html'>Toutes les activités →</a>")
                    + "".join(carte_html(c) for c in cs[:6]))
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
    text = "\n".join(body)
    return page("Classe clé en main — enseignant remplaçant", sigles(text) + lexique(re.sub(r"<[^>]+>", " ", text)),
                top=topbar("", "home"), chemin="")


# --------------------------------------------------------------------------- fichiers annexes
def sitemap(today: str) -> str:
    urls = "".join(f"<url><loc>{SITE_URL}{p}</loc><lastmod>{today}</lastmod></url>"
                   for p in ("", "activites.html", "programmes.html", "circulaires.html"))
    return ("<?xml version='1.0' encoding='UTF-8'?>\n"
            f"<urlset xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'>{urls}</urlset>\n")


def robots() -> str:
    return f"User-agent: *\nAllow: /\nSitemap: {SITE_URL}sitemap.xml\n"


# --------------------------------------------------------------------------- génération
def build(docs_dir: Path = DOCS, today: str | None = None, base: Path = CONTENUS, web_path: Path | None = None) -> dict:
    today = today or paris_today()
    progs, textes, kit = load_programmes(base), load_textes(base), load_kit(base)
    errors = check(progs, textes)
    if errors:
        raise ValueError("Contenus invalides :\n- " + "\n- ".join(errors))
    web = load_web(web_path)
    cs = cartes(web.get("items", []), today)
    for name in OBSOLETES:
        p = docs_dir / name
        if p.is_dir():
            shutil.rmtree(p)
        elif p.exists():
            p.unlink()
    _write(docs_dir / "index.html", page_accueil(progs, textes, kit, today, web, cs))
    _write(docs_dir / "activites.html", page_activites(web, cs, today))
    _write(docs_dir / "activites.json", json.dumps(cs, ensure_ascii=False, separators=(",", ":")))
    _write(docs_dir / "programmes.html", page_programmes(progs, today))
    _write(docs_dir / "circulaires.html", page_circulaires(textes, today))
    _write(docs_dir / "favicon.svg", FAVICON)
    _write(docs_dir / "sitemap.xml", sitemap(today))
    _write(docs_dir / "robots.txt", robots())
    return {"activites": len(cs), "publications": len(web.get("items", [])), "programmes": len(progs),
            "textes": len(textes), "statuts": {s: sum(1 for t in textes if statut_texte(t, today) == s) for s in STATUTS}}


def main() -> None:
    print(json.dumps(build(), ensure_ascii=False))


if __name__ == "__main__":
    main()
