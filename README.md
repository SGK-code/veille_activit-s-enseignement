# Classe clé en main — enseignant remplaçant (premier degré, Haut-Rhin)

Un site, mis à jour automatiquement chaque lundi, pour préparer une journée de remplacement :

| Page | Contenu | Où le modifier |
|---|---|---|
| **Activités** (`docs/activites.html`) | Uniquement des activités **créées par des enseignants** et publiées sur leurs sites, trouvées automatiquement, classées par cycle, niveau et matière (dont **Découvrir le monde** : explorer et questionner le monde, cycles 1 et 2), avec un lien vers l'auteur, dont les **arts visuels** (rubriques « Arts » des blogs suivis) ; une **recherche en direct** interroge le moteur de recherche des sites d'enseignants pour toute demande (« à la manière de Kandinsky », « fractions CM1 »…) ; les variantes d'une même activité (leçon, exercices, évaluation) sont regroupées sur une carte et la liste se charge au fil de la lecture (`docs/activites.json`) | rien à faire (sites de départ : `contenus/sources.toml`) |
| **Programmes** (`docs/programmes.html`) | Chaque programme résumé, son calendrier d'application niveau par niveau (2024 → 2027) avec un statut **par niveau** (« CP : remplacé ; CE1, CE2 : bientôt remplacé ») et un tableau « Ma classe aujourd'hui » | `contenus/programmes.toml` |
| **Circulaires** (`docs/circulaires.html`) | Textes nationaux et du Haut-Rhin (brigade départementale, titulaires de secteur), classés *en vigueur*, *bientôt obsolètes*, *à venir* et *abrogés*, **avec un lien vers chaque texte officiel** (BO ou Légifrance) | `contenus/circulaires.toml` |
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
dépôt : GitHub Pages republie alors le site en ligne. Avant de publier, il lance les tests puis
`python -m ecole.controle`, qui vérifie que les compteurs concordent (activités par cycle et non classées, sites
suivis, programmes appliqués), qu'aucun extrait ne garde de reste de WordPress et que chaque texte officiel a une
source : **en cas de problème, rien n'est publié** et GitHub envoie un courriel d'échec. Pour la lancer tout de suite : onglet **Actions** du dépôt →
« Mise à jour du site » → **Run workflow**. Avant de modifier le projet sur l'ordinateur, faire `git pull` pour
récupérer ces mises à jour.

## Mise à jour sur l'ordinateur (facultatif)

`installer-tache.ps1` peut aussi installer une tâche dans le **Planificateur de tâches Windows** : chaque lundi à 8 h (ou au
prochain démarrage si l'ordinateur était éteint), elle lance `mettre-a-jour.ps1`. Cette mise à jour ne touche que le
site local ; la mise à jour en ligne est faite par GitHub. Dans les deux cas, la mise à jour :

1. lit les nouvelles publications des sites d'enseignants suivis, ainsi que les **fiches de préparation partagées
   sur Edumoov** (séquences et séances, avec niveau, domaine et auteur ; Edumoov n'ayant pas de flux RSS, ses pages
   de liste par cycle sont lues directement : `type = "edumoov"` dans `contenus/sources.toml`) ;
2. **découvre de nouveaux sites d'enseignants** en suivant les liens que publient les sites déjà suivis (articles,
   listes de blogs amis). Un site n'est ajouté que s'il est en français, actif depuis moins d'un an et consacré
   surtout à l'école primaire ; les sites refusés sont retestés au bout de quatre mois ;
3. classe chaque activité par cycle, niveau et matière (le niveau écrit dans le titre prime), et écarte ce qui vise le
   collège ou n'est pas une activité : articles protégés par mot de passe, actualités du blog (« Mises à jour »,
   vœux, nouvelle déco), pages commerciales (« à petit prix », coffrets, collaborations), concours. Les mots écartés
   pour toutes les sources sont dans `EXCLURE_TITRE` (`ecole/decouverte.py`) ; ceux propres à un site, dans son bloc
   de `contenus/sources.toml` (`exclure = [...]`). Les extraits sont nettoyés des restes de WordPress ;
4. lit aussi les **rubriques thématiques** déclarées dans `flux_extra` (`contenus/sources.toml`), par exemple la
   rubrique « Arts visuels » d'un blog : elles remontent les anciennes activités de cette matière ;
5. note les sites qui acceptent la **recherche en direct** (moteur de recherche WordPress ouvert aux autres sites) ;
6. recalcule le statut des circulaires et des programmes à la date du jour, puis régénère le site.

## Recherche en direct

Sur la page Activités (ou depuis la case « Chercher » de l'accueil), « Chercher en direct » envoie la demande au moteur
de recherche de chaque site d'enseignant suivi qui l'accepte (sites WordPress, liste mise à jour chaque lundi). Les
articles trouvés, même anciens, s'affichent aussitôt avec leur niveau quand le titre l'indique, ainsi que les sites
qui en parlent le plus. Un lien propose ensuite de chercher d'autres sites d'enseignants sur tout le web. Tout se
passe dans le navigateur de l'utilisateur : le site reste une simple page GitHub Pages, sans serveur.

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
  `contenus/circulaires.toml` avec son lien (`lien`) ; un texte qui s'applique niveau par niveau prend un champ
  `application`, un calendrier (évaluations…) un champ `etapes`. Le format est décrit en tête du fichier.
- Les sigles (PAI, BO, DSDEN…) sont expliqués par une infobulle et un lexique en bas des pages ; la liste est dans
  `SIGLES` (`ecole/rendu.py`).
- Sources des programmes et circulaires : Bulletin officiel de l'Éducation nationale (BO n° 41 de 2024, n° 6 et 16
  de 2025, n° 12, 19, 22 et 24 de 2026), calendrier officiel des nouveaux programmes (juillet 2026), annexe 3
  (« Les postes ») de la circulaire du mouvement 2026 de la DSDEN du Haut-Rhin.

## Licences

Code sous licence MIT ([LICENSE](LICENSE)) ; résumés des programmes et des textes officiels sous licence CC BY 4.0 ;
les activités restent la propriété de leurs auteurs. Détails : [LICENCE-CONTENUS.md](LICENCE-CONTENUS.md).

## Installation sur un autre ordinateur

```powershell
py -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.\installer-tache.ps1
.\mettre-a-jour.ps1
```
