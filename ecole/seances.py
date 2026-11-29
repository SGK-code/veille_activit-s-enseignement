"""Séances clé en main (contenus/seances/*.toml), classées par domaine puis par compétence travaillée.

Chaque séance est reliée aux activités d'enseignants trouvées sur le web (data/activites_web.json) qui travaillent la
même compétence au même cycle : elles s'affichent sous la fiche, avec un lien vers leur auteur.
"""
from __future__ import annotations

import re
import tomllib
from pathlib import Path

from .decouverte import norm
from .rendu import esc, md_html, page, section, tag, topbar

CYCLES = {1: ("Cycle 1", "Maternelle · PS, MS, GS"), 2: ("Cycle 2", "CP, CE1, CE2"), 3: ("Cycle 3", "CM1, CM2")}
NIVEAUX = ["PS", "MS", "GS", "CP", "CE1", "CE2", "CM1", "CM2"]
CYCLE_DE = {"PS": 1, "MS": 1, "GS": 1, "CP": 2, "CE1": 2, "CE2": 2, "CM1": 3, "CM2": 3}
LIEES_MAX = 4

# Compétences travaillées, dans l'ordre d'affichage : domaine, puis mots-clés qui servent à relier une séance aux
# activités d'enseignants (cherchés dans le titre et les catégories de l'article, sans accents).
COMPETENCES: dict[str, tuple[str, list[str]]] = {
    "Comprendre et s'exprimer à l'oral": ("Français et langage", [
        "langage oral", "oral", "expose", "poesie", "recitation", "langage", "parler"]),
    "Lire : code et fluence": ("Français et langage", [
        "phonologie", "conscience phonologique", "syllabe", "son", "fluence", "lecture a voix haute", "decodage",
        "alphabet", "lettre", "principe alphabetique", "methode de lecture", "graphie"]),
    "Lire : comprendre des textes": ("Français et langage", [
        "comprehension", "album", "litterature", "rallye lecture", "roman", "conte", "lecture suivie", "tapuscrit"]),
    "Écrire": ("Français et langage", [
        "ecriture", "production d'ecrit", "ecrire", "copie", "graphisme", "geste d'ecriture", "cursive",
        "jogging d'ecriture"]),
    "Étudier la langue": ("Français et langage", [
        "grammaire", "conjugaison", "orthographe", "dictee", "vocabulaire", "etude de la langue", "homophone",
        "lexique", "nature des mots"]),
    "Nombres et numération": ("Mathématiques", [
        "numeration", "nombre", "fraction", "decimaux", "decimal", "denombrement", "denombrer", "quantite",
        "comptine numerique", "dizaine", "centaine"]),
    "Calculer": ("Mathématiques", [
        "calcul mental", "calcul", "tables", "automatisme", "addition", "soustraction", "multiplication", "division",
        "complement"]),
    "Résoudre des problèmes": ("Mathématiques", [
        "probleme", "proportionnalite", "diagramme", "graphique", "enigme mathematique"]),
    "Grandeurs et mesures": ("Mathématiques", [
        "mesure", "longueur", "monnaie", "masse", "contenance", "heure", "aire", "perimetre", "grandeur", "euro"]),
    "Espace, géométrie et algorithmique": ("Mathématiques", [
        "geometrie", "figure", "quadrillage", "solide", "algorithme", "symetrie", "formes", "tangram",
        "programmation informatique", "codage"]),
    "Explorer le vivant et le corps": ("Découvrir le monde", [
        "vivant", "animal", "animaux", "plante", "vegetal", "vegetaux", "corps humain", "cinq sens", "5 sens",
        "hygiene", "sante", "elevage", "plantation", "escargot", "dent", "alimentation", "graine", "papillon"]),
    "Explorer la matière et les objets": ("Découvrir le monde", [
        "matiere", "eau", "air", "aimant", "electricite", "objet", "flotte", "melange", "etats de l'eau",
        "ombre", "lumiere", "technologie"]),
    "Se repérer dans le temps": ("Découvrir le monde", [
        "se reperer dans le temps", "temps qui passe", "calendrier", "frise", "jours de la semaine", "saison",
        "date", "autrefois", "duree", "chronologie", "poutre du temps"]),
    "Se repérer dans l'espace": ("Découvrir le monde", [
        "se reperer dans l'espace", "plan", "carte", "maquette", "paysage", "pays", "tour du monde", "continent",
        "planisphere", "globe", "quartier", "enfants du monde"]),
    "Le vivant, la santé et l'environnement": ("Sciences et technologie", [
        "vivant", "classification", "ecosysteme", "corps humain", "sante", "alimentation", "environnement",
        "biodiversite", "plante", "animaux", "chaine alimentaire"]),
    "Matière, mouvement et énergie": ("Sciences et technologie", [
        "matiere", "melange", "energie", "mouvement", "meteo", "electricite", "astronomie", "systeme solaire",
        "etats de l'eau"]),
    "Concevoir et réaliser un objet": ("Sciences et technologie", [
        "technologie", "objet technique", "robot", "scratch", "codage", "fabriquer", "maquette"]),
    "Histoire : se repérer dans le temps": ("Histoire-géographie", [
        "histoire", "frise", "prehistoire", "antiquite", "moyen age", "moyen-age", "revolution", "roi", "chateau",
        "guerre", "chronologie", "siecle"]),
    "Géographie : se repérer dans l'espace": ("Histoire-géographie", [
        "geographie", "carte", "paysage", "france", "europe", "territoire", "habiter", "pays", "planisphere"]),
    "Respecter autrui": ("EMC", ["respect", "harcelement", "regles de vie", "politesse", "conflit"]),
    "Partager les valeurs de la République": ("EMC", [
        "republique", "laicite", "symbole", "citoyen", "marianne", "devise", "drapeau"]),
    "Débattre, s'engager, exercer son esprit critique": ("EMC", [
        "debat", "esprit critique", "media", "fake news", "conseil d'eleves", "conseil de classe", "engagement",
        "philo", "delegue"]),
    "Se connaître et exprimer ses émotions": ("Vivre ensemble et EVAR", [
        "emotion", "sentiment", "estime de soi", "competences psychosociales", "meteo des emotions", "colere"]),
    "Vivre ensemble : respect, égalité, protection": ("Vivre ensemble et EVAR", [
        "vivre ensemble", "egalite", "filles et garcons", "cooperation", "climat de classe", "harcelement", "evar",
        "classe paisible"]),
    "Comprendre l'oral": ("Langues vivantes", ["anglais", "english", "allemand", "langue vivante", "lve", "lver"]),
    "S'exprimer et interagir à l'oral": ("Langues vivantes", [
        "anglais", "english", "allemand", "langue vivante", "lve", "lver"]),
    "Lire et découvrir la culture": ("Langues vivantes", [
        "anglais", "english", "allemand", "christmas", "culture anglo"]),
    "Pratiquer les arts plastiques et visuels": ("Arts et musique", [
        "arts plastiques", "arts visuels", "peinture", "dessin", "artiste", "oeuvre", "collage", "histoire de l'art",
        "art du jour"]),
    "Chanter, écouter et explorer les sons": ("Arts et musique", [
        "musique", "chant", "chanson", "comptine", "ecoute musicale", "rythme", "instrument", "chorale"]),
    "Spectacle vivant": ("Arts et musique", ["theatre", "danse", "marionnette", "spectacle", "mime"]),
    "Courir, sauter, lancer": ("EPS", ["athletisme", "course", "lancer", "sauter", "endurance", "cross"]),
    "Adapter ses déplacements": ("EPS", [
        "orientation", "parcours", "equilibre", "natation", "motricite", "gymnastique", "escalade", "velo"]),
    "S'exprimer avec son corps": ("EPS", ["danse", "expression corporelle", "mime", "acrosport", "cirque"]),
    "Coopérer et s'opposer": ("EPS", ["jeux collectifs", "jeu collectif", "jeux sportifs", "balle", "ballon",
                                      "lutte", "jeux de cour"]),
}
DOMAINES = list(dict.fromkeys(d for d, _ in COMPETENCES.values()))
REQUIRED = ("id", "titre", "cycle", "niveaux", "domaine", "competence_travaillee", "competence", "duree", "objectif",
            "deroulement")


# --------------------------------------------------------------------------- chargement et contrôle
def load_seances(base: Path) -> list[dict]:
    seances: list[dict] = []
    for p in sorted((base / "seances").glob("*.toml")):
        with p.open("rb") as f:
            seances += tomllib.load(f).get("seance", [])
    return seances


def check_seances(seances: list[dict], programmes: set[str] | None = None) -> list[str]:
    """Erreurs de saisie : champ manquant, identifiant en double, niveau hors cycle, compétence inconnue…"""
    errors, seen = [], set()
    for s in seances:
        sid = s.get("id", "?")
        errors += [f"séance {sid} : champ « {k} » manquant" for k in REQUIRED if not s.get(k)]
        if sid in seen:
            errors.append(f"séance {sid} : identifiant en double")
        seen.add(sid)
        if not re.fullmatch(r"[a-z0-9-]+", sid):
            errors.append(f"séance {sid} : l'identifiant ne doit contenir que a-z, 0-9 et -")
        if s.get("cycle") not in CYCLES:
            errors.append(f"séance {sid} : cycle inconnu {s.get('cycle')}")
        bad = [n for n in s.get("niveaux", []) if CYCLE_DE.get(n) != s.get("cycle")]
        if bad:
            errors.append(f"séance {sid} : niveau(x) {bad} hors du cycle {s.get('cycle')}")
        comp = s.get("competence_travaillee")
        if comp and comp not in COMPETENCES:
            errors.append(f"séance {sid} : compétence travaillée inconnue « {comp} »")
        elif comp and COMPETENCES[comp][0] != s.get("domaine"):
            errors.append(f"séance {sid} : « {comp} » relève du domaine {COMPETENCES[comp][0]}, pas {s.get('domaine')}")
        if programmes is not None and s.get("programme") and s["programme"] not in programmes:
            errors.append(f"séance {sid} : programme inconnu « {s['programme']} »")
    return errors


def ordre(s: dict) -> tuple:
    comps = list(COMPETENCES)
    return (DOMAINES.index(s["domaine"]), comps.index(s["competence_travaillee"]), s["cycle"],
            NIVEAUX.index(s["niveaux"][0]), s["titre"])


# --------------------------------------------------------------------------- activités d'enseignants liées
def _rx(mots: list[str]) -> re.Pattern:
    return re.compile(r"\b(" + "|".join(re.escape(norm(m)) for m in mots) + r")s?\b")


# matières de la page « Activités » (ecole/decouverte.py) qui correspondent à chaque domaine des séances
MATIERES_DU_DOMAINE = {
    "Français et langage": {"Français"},
    "Mathématiques": {"Mathématiques"},
    "Découvrir le monde": {"Découvrir le monde", "Sciences", "Histoire-géographie"},
    "Sciences et technologie": {"Sciences"},
    "Histoire-géographie": {"Histoire-géographie"},
    "EMC": {"EMC"},
    "Vivre ensemble et EVAR": {"Vivre ensemble et EVAR", "EMC"},
    "Langues vivantes": {"Langues vivantes"},
    "Arts et musique": {"Arts", "Musique"},
    "EPS": {"EPS"},
}
_VIDES = {"dans", "pour", "avec", "quoi", "vraiment", "plus", "quel", "quelle", "notre", "votre", "leur", "sont",
          "fait", "faire", "grand", "grande", "petit", "petite", "tous", "toutes", "comme", "entre", "ecole", "classe",
          "jouer", "joue", "mots", "deux", "trois", "quand", "chez", "cette", "elle", "elles", "mais", "sans", "vers",
          "veut", "jour", "jours", "bien", "tout", "toute"}


def mots_specifiques(s: dict) -> list[str]:
    """Mots propres à la séance (titre et mots_cles) : ils font remonter les activités les plus proches."""
    words = re.findall(r"[a-z]+", norm(s["titre"].replace("'", " ")))
    out = [w[:-1] if w.endswith("s") and len(w) > 4 else w for w in words if len(w) >= 4 and w not in _VIDES]
    return list(dict.fromkeys(out + [norm(m) for m in s.get("mots_cles", [])]))


def liees(s: dict, items: list[dict], limit: int = LIEES_MAX) -> list[dict]:
    """Activités d'enseignants du même cycle et du même domaine qui travaillent la même compétence ; celles qui
    partagent les mots propres à la séance passent en premier."""
    rx_comp = _rx(COMPETENCES[s["competence_travaillee"]][1])
    spec = mots_specifiques(s)
    rx_spec = _rx(spec) if spec else None
    mats = MATIERES_DU_DOMAINE.get(s["domaine"], set())
    found = []
    for it in items:
        if s["cycle"] not in it.get("cycles", []) or not mats & set(it.get("matieres", [])):
            continue
        head = norm(it["titre"] + " " + " ".join(it.get("categories", [])))
        comp = {m.group(1) for m in rx_comp.finditer(head)}
        own = {m.group(1) for m in rx_spec.finditer(head)} if rx_spec else set()
        if not comp and not own:
            continue
        niv = 1 if set(s["niveaux"]) & set(it.get("niveaux", [])) else 0
        found.append((3 * len(own) + len(comp) + niv, it.get("date") or it.get("trouve_le") or "", it))
    found.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [it for _, _, it in found[:limit]]


def liees_html(lst: list[dict], prefix: str = "") -> str:
    if not lst:
        return ""
    rows = "".join(
        f"<li><a href='{esc(it['lien'], quote=True)}' rel='noopener' target='_blank'>{esc(it['titre'])} ↗</a> "
        f"<span class='muted'>· {esc(it['source'])}</span></li>" for it in lst)
    return (f"<h4>Activités d'enseignants liées</h4><ul>{rows}</ul>"
            f"<p class='muted'>Trouvées sur des sites d'enseignants : voir aussi la page "
            f"<a href='{prefix}activites.html'>Activités</a>.</p>")


# --------------------------------------------------------------------------- HTML
def _inline(text: str) -> str:
    h = md_html(text).strip()
    return h[3:-4] if h.startswith("<p>") and h.endswith("</p>") and h.count("<p>") == 1 else h


def _ul(items) -> str:
    return "<ul>" + "".join(f"<li>{_inline(i)}</li>" for i in items) + "</ul>" if items else ""


def fiche_html(s: dict, lies: list[dict], prefix: str = "") -> str:
    parts = [f"<h4>Objectif</h4><p>{_inline(s['objectif'])}</p>"]
    if s.get("materiel"):
        parts.append("<h4>Matériel</h4>" + _ul(s["materiel"]))
    parts.append("<h4>Déroulement</h4><ol>" + "".join(f"<li>{_inline(x)}</li>" for x in s["deroulement"]) + "</ol>")
    diff = [x for x in (s.get("aide") and f"**Pour aider :** {s['aide']}",
                        s.get("defi") and f"**Pour aller plus loin :** {s['defi']}") if x]
    if diff:
        parts.append("<h4>Différenciation</h4>" + _ul(diff))
    if s.get("trace"):
        parts.append(f"<h4>Trace et évaluation</h4><p>{_inline(s['trace'])}</p>")
    if s.get("astuce"):
        parts.append(f"<div class='tip'><b>Astuce de remplaçant :</b> {_inline(s['astuce'])}</div>")
    parts.append(f"<div class='noprint'>{liees_html(lies, prefix)}</div>")
    return "<div class='fiche'>" + "".join(parts) + "</div>"


def _tags(s: dict) -> str:
    return (tag(CYCLES[s["cycle"]][0], f"cy{s['cycle']}") + tag(" · ".join(s["niveaux"]), "date")
            + tag(s["domaine"]) + tag(f"⏱ {s['duree']}") + (tag(s["modalite"]) if s.get("modalite") else ""))


def seance_card(s: dict, lies: list[dict]) -> str:
    q = " ".join(str(x) for x in (s["titre"], s["domaine"], s.get("sous_domaine"), s["competence_travaillee"],
                                  s["competence"], s["objectif"], " ".join(s["niveaux"])) if x).lower()
    sous = f"{esc(s['sous_domaine'])} · " if s.get("sous_domaine") else ""
    nb = f" · {len(lies)} activité{'s' if len(lies) > 1 else ''} d'enseignants liée{'s' if len(lies) > 1 else ''}" if lies else ""
    return (f"<article class='card seance cy{s['cycle']}' data-cycle='{s['cycle']}' "
            f"data-niv='{esc(' '.join(s['niveaux']))}' data-dom='{esc(s['domaine'], quote=True)}' "
            f"data-comp='{esc(s['competence_travaillee'], quote=True)}' data-q='{esc(q, quote=True)}'>"
            f"<div class='tags'>{_tags(s)}</div>"
            f"<h3><a href='seances/{s['id']}.html'>{esc(s['titre'])}</a></h3>"
            f"<p class='muted comp'>{sous}{esc(s['competence'])}</p>"
            f"<details><summary>Voir la séance{esc(nb)}</summary>{fiche_html(s, lies)}"
            f"<p class='noprint'><a class='btn ghost' href='seances/{s['id']}.html'>Fiche imprimable</a></p>"
            f"</details></article>")


SEANCES_JS = """
<script>
(function(){
  var items=[].slice.call(document.querySelectorAll('.seance')), comps=[].slice.call(document.querySelectorAll('.comp-grp')),
      doms=[].slice.call(document.querySelectorAll('.dom-grp'));
  var cyc=(location.hash.match(/^#c([123])$/)||[])[1]||'all', niv='', dom='', comp='', q='';
  var nivSel=document.getElementById('niv'), domSel=document.getElementById('dom'), compSel=document.getElementById('comp');
  var s=document.getElementById('q'), count=document.getElementById('count'), empty=document.getElementById('empty');
  var allComps=compSel?[].slice.call(compSel.options).map(function(o){return [o.value,o.text,o.dataset.d||''];}):[];
  function fillComps(){
    if(!compSel) return;
    var keep=compSel.value; compSel.innerHTML='';
    allComps.forEach(function(c){
      if(c[0]===''||!dom||c[2]===dom){ var o=document.createElement('option'); o.value=c[0]; o.text=c[1]; o.dataset.d=c[2]; compSel.appendChild(o); }
    });
    compSel.value=[].some.call(compSel.options,function(o){return o.value===keep;})?keep:''; comp=compSel.value;
  }
  function apply(){
    var shown=0;
    items.forEach(function(e){
      var ok=(cyc==='all'||e.dataset.cycle===cyc)&&(!niv||(' '+e.dataset.niv+' ').indexOf(' '+niv+' ')>=0)
        &&(!dom||e.dataset.dom===dom)&&(!comp||e.dataset.comp===comp)&&(!q||e.dataset.q.indexOf(q)>=0);
      e.style.display=ok?'':'none'; if(ok) shown++;
    });
    comps.concat(doms).forEach(function(g){
      var n=g.querySelectorAll('.seance:not([style*="none"])').length;
      g.style.display=n?'':'none'; var b=g.querySelector('.count'); if(b) b.textContent=n;
    });
    if(count) count.textContent=shown+' séance'+(shown>1?'s':'');
    if(empty) empty.style.display=shown?'none':'';
    document.querySelectorAll('.tools button[data-c]').forEach(function(b){ b.classList.toggle('on', b.dataset.c===cyc); });
  }
  document.querySelectorAll('.tools button[data-c]').forEach(function(b){
    b.addEventListener('click',function(){
      cyc=b.dataset.c;
      if(nivSel&&niv&&cyc!=='all'&&nivSel.selectedOptions[0].dataset.c!==cyc){ nivSel.value=''; niv=''; }
      try{history.replaceState(null,'',cyc==='all'?location.pathname:'#c'+cyc);}catch(e){}
      apply();
    });
  });
  if(nivSel) nivSel.addEventListener('change',function(){ niv=nivSel.value; var c=niv?nivSel.selectedOptions[0].dataset.c:''; if(c) cyc=c; apply(); });
  if(domSel){ domSel.addEventListener('change',function(){ dom=domSel.value; fillComps(); apply(); }); }
  if(compSel) compSel.addEventListener('change',function(){ comp=compSel.value; apply(); });
  if(s) s.addEventListener('input',function(){ q=s.value.trim().toLowerCase(); apply(); });
  fillComps(); apply();
})();
</script>
"""


def page_seances(seances: list[dict], items: list[dict], footer: str = "") -> str:
    seances = sorted(seances, key=ordre)
    lies = {s["id"]: liees(s, items) for s in seances}
    per_cycle = {c: sum(1 for s in seances if s["cycle"] == c) for c in CYCLES}
    used = list(dict.fromkeys(s["competence_travaillee"] for s in seances))
    dom_used = [d for d in DOMAINES if any(s["domaine"] == d for s in seances)]
    body = [
        "<div class='hero'><p class='eyebrow'>Séances clé en main</p><h1>Des séances prêtes, rangées par compétence</h1>"
        "<p class='lead'>Des séances courtes, avec peu de matériel, pour tenir une classe dès la première heure. Elles sont "
        "rangées par domaine puis par <b>compétence travaillée</b> : choisis ce que tu veux faire travailler, puis le "
        "cycle. Chaque fiche donne l'objectif, le déroulé, la différenciation, une trace écrite et des activités "
        "d'enseignants liées.</p>",
        "<div class='stats'>" + "".join(
            f"<div class='stat'><b>{v}</b><span>{esc(lbl)}</span></div>"
            for v, lbl in [(len(seances), "séances"), (len(used), "compétences travaillées")]
            + [(per_cycle[c], f"{CYCLES[c][0]} · {CYCLES[c][1]}") for c in CYCLES]) + "</div></div>",
        "<div class='tools'>" + "".join(
            f"<button data-c='{k}'>{t}</button>" for k, t in [("all", "Tous les cycles")] + [(str(c), CYCLES[c][0]) for c in CYCLES])
        + "<select id='niv' aria-label='Niveau'><option value=''>Tous les niveaux</option>"
        + "".join(f"<option value='{n}' data-c='{CYCLE_DE[n]}'>{n}</option>" for n in NIVEAUX) + "</select>"
        + "<select id='dom' aria-label='Domaine'><option value=''>Tous les domaines</option>"
        + "".join(f"<option value='{esc(d, quote=True)}'>{esc(d)}</option>" for d in dom_used) + "</select>"
        + "<select id='comp' aria-label='Compétence travaillée'><option value=''>Toutes les compétences</option>"
        + "".join(f"<option value='{esc(c, quote=True)}' data-d='{esc(COMPETENCES[c][0], quote=True)}'>{esc(c)}</option>"
                  for c in used) + "</select>"
        + "<input id='q' type='search' placeholder='Rechercher : fractions, aimant, comptine, débat…' aria-label='Rechercher'>"
        + "<span id='count' class='muted'></span></div>",
    ]
    for d in dom_used:
        group = [s for s in seances if s["domaine"] == d]
        anchor = "d-" + re.sub(r"[^a-z0-9]+", "-", norm(d)).strip("-")
        body.append(f"<section class='dom-grp' id='{anchor}'>{section(d, len(group))}")
        for comp in [c for c in used if COMPETENCES[c][0] == d]:
            sub = [s for s in group if s["competence_travaillee"] == comp]
            body.append(f"<div class='comp-grp'><h3 class='dom'>{esc(comp)} <span class='count'>{len(sub)}</span></h3>")
            body += [seance_card(s, lies[s["id"]]) for s in sub]
            body.append("</div>")
        body.append("</section>")
    body.append("<p id='empty' class='empty' style='display:none'>Aucune séance ne correspond à ces filtres.</p>")
    body.append(footer)
    return page("Séances clé en main — Classe clé en main", "\n".join(body) + SEANCES_JS, top=topbar("", "seances"))


def page_fiche(s: dict, items: list[dict], prog_titles: dict[str, str], footer: str = "") -> str:
    prog = ""
    if s.get("programme") in prog_titles:
        prog = (f"<p class='muted'>Programme de référence : <a href='../programmes.html#{s['programme']}'>"
                f"{esc(prog_titles[s['programme']])}</a></p>")
    body = (f"<p class='noprint back'><a href='../seances.html#c{s['cycle']}'>← Toutes les séances du "
            f"{CYCLES[s['cycle']][0].lower()}</a></p>"
            f"<div class='hero'><p class='eyebrow'>Séance clé en main · {esc(s['domaine'])}</p>"
            f"<h1>{esc(s['titre'])}</h1><div class='tags'>{_tags(s)}</div>"
            f"<p class='lead'><b>Compétence travaillée :</b> {esc(s['competence_travaillee'])}"
            f"{' · ' + esc(s['sous_domaine']) if s.get('sous_domaine') else ''}<br>{esc(s['competence'])}</p>{prog}"
            f"<p class='noprint'><button class='btn' onclick='window.print()'>Imprimer la fiche</button></p></div>"
            f"<div class='card cy{s['cycle']}'>{fiche_html(s, liees(s, items), '../')}</div>{footer}")
    return page(f"{s['titre']} — séance clé en main", body, top=topbar("../", "seances"))
