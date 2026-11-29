# Classe clé en main — enseignant remplaçant (premier degré, Haut-Rhin)

Un site, mis à jour automatiquement chaque lundi, pour préparer une journée de remplacement :

| Page | Contenu | Où le modifier |
|---|---|---|
| **Séances** (`docs/seances.html`, fiches imprimables dans `docs/seances/`) | 132 séances clé en main, rangées par domaine puis par **compétence travaillée** (ex. « Lire : code et fluence », « Se repérer dans le temps »), avec objectif, matériel, déroulé, différenciation, trace écrite et les **activités d'enseignants liées** | `contenus/seances/cycle1.toml`, `cycle2.toml`, `cycle3.toml` ; liste des compétences et de leurs mots-clés : `ecole/seances.py` |
| **Activités** (`docs/activites.html`) | Uniquement des activités **créées par des enseignants** et publiées sur leurs sites, trouvées automatiquement, classées par cycle, niveau et matière (dont **Découvrir le monde** : explorer et questionner le monde, cycles 1 et 2), avec un lien vers l'auteur | rien à faire (sites de départ : `contenus/sources.toml`) |
| **Programmes** (`docs/programmes.html`) | Chaque programme résumé, son calendrier d'application niveau par niveau (2024 → 2027) et un tableau « Ma classe aujourd'hui » | `contenus/programmes.toml` |
| **Circulaires** (`docs/circulaires.html`) | Textes nationaux et du Haut-Rhin (brigade départementale, titulaires de secteur), classés *en vigueur*, *bientôt obsolètes*, *à venir* et *abrogés* | `contenus/circulaires.toml` |
| **Accueil** (`docs/index.html`) | Choix du cycle, nouvelles activités de la semaine, prochains changements, liste « en arrivant dans une classe » | `contenus/kit.toml` |

## Voir le site

```powershell
.\voir-site.ps1
```
Le site s'ouvre dans le navigateur (Ctrl+C dans la fenêtre pour l'arrêter).

Le site est aussi en ligne : https://sgk-code.github.io/veille_activit-s-enseignement/

## Mise à jour automatique du lundi (GitHub Actions)

Chaque lundi vers 7 h (heure de Paris), GitHub lance `.github/workflows/mise-a-jour.yml`, même si l'ordinateur est
éteint. Il fait la mise à jour décrite ci-dessous, puis enregistre `data/activites_web.json` et `docs/` dans le
dépôt : GitHub Pages republie alors le site en ligne. Pour la lancer tout de suite : onglet **Actions** du dépôt →
« Mise à jour du site » → **Run workflow**. Avant de modifier le projet sur l'ordinateur, faire `git pull` pour
récupérer ces mises à jour.

## Mise à jour sur l'ordinateur (facultatif)

`installer-tache.ps1` peut aussi installer une tâche dans le **Planificateur de tâches Windows** : chaque lundi à 8 h (ou au
prochain démarrage si l'ordinateur était éteint), elle lance `mettre-a-jour.ps1`. Cette mise à jour ne touche que le
site local ; la mise à jour en ligne est faite par GitHub. Dans les deux cas, la mise à jour :

1. lit les nouvelles publications des sites d'enseignants suivis ;
2. **découvre de nouveaux sites d'enseignants** en suivant les liens que publient les sites déjà suivis (articles,
   listes de blogs amis). Un site n'est ajouté que s'il est en français, actif depuis moins d'un an et consacré
   surtout à l'école primaire ; les sites refusés sont retestés au bout de quatre mois ;
3. classe chaque activité par cycle, niveau et matière, et écarte ce qui vise le collège ou n'est pas pédagogique ;
4. recalcule le statut des circulaires et des programmes à la date du jour, puis régénère le site.

Le journal des mises à jour est dans `data/mise-a-jour.log`.

Commandes utiles :
```powershell
.\mettre-a-jour.ps1                  # lancer la mise à jour tout de suite
.\installer-tache.ps1 -Retirer       # retirer la tâche du lundi
.\installer-tache.ps1                # la réinstaller
.venv\Scripts\python.exe -m pytest   # vérifier le code et les contenus
```

Pour **écarter un site** trouvé automatiquement, ajoute son adresse dans `exclure_sites` en haut de
`contenus/sources.toml` : il disparaît avec ses activités à la mise à jour suivante.

## Bon à savoir

- Le site n'affiche que le titre, un court extrait et le lien de chaque activité : les fiches restent sur le site de
  leur auteur, qui en garde les droits (usage en classe, pas de rediffusion).
- Le niveau et la matière sont devinés à partir du titre et des catégories de l'article : en cas de doute, vérifie
  sur la page de l'auteur.
- Les classements des textes (en vigueur, bientôt obsolète, à venir) se recalculent tout seuls à partir des dates.
  Quand un nouveau texte paraît (par exemple la circulaire de rentrée 2027), ajoute-le dans
  `contenus/circulaires.toml`.
- Sources des programmes et circulaires : Bulletin officiel de l'Éducation nationale (BO n° 41 de 2024, n° 6 et 16
  de 2025, n° 12, 19, 22 et 24 de 2026), calendrier officiel des nouveaux programmes (juillet 2026), annexe 3
  (« Les postes ») de la circulaire du mouvement 2026 de la DSDEN du Haut-Rhin.

## Installation sur un autre ordinateur

```powershell
py -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.\installer-tache.ps1
.\mettre-a-jour.ps1
```
