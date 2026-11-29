# Classe clé en main — enseignant remplaçant (premier degré, académie de Strasbourg)

Un site local, mis à jour automatiquement chaque lundi, pour préparer une journée de remplacement :

| Page | Contenu | Où le modifier |
|---|---|---|
| **Activités** (`docs/activites.html`) | Uniquement des activités **créées par des enseignants** et publiées sur leurs sites, trouvées automatiquement, classées par cycle, niveau et matière, avec un lien vers l'auteur | rien à faire (sites de départ : `contenus/sources.toml`) |
| **Programmes** (`docs/programmes.html`) | Chaque programme résumé, son calendrier d'application niveau par niveau (2024 → 2027) et un tableau « Ma classe aujourd'hui » | `contenus/programmes.toml` |
| **Circulaires** (`docs/circulaires.html`) | Textes nationaux et départementaux (Bas-Rhin, Haut-Rhin), classés *en vigueur*, *bientôt obsolètes*, *à venir* et *abrogés* | `contenus/circulaires.toml` |
| **Accueil** (`docs/index.html`) | Choix du cycle, nouvelles activités de la semaine, prochains changements, liste « en arrivant dans une classe » | `contenus/kit.toml` |

## Voir le site

```powershell
.\voir-site.ps1
```
Le site s'ouvre dans le navigateur (Ctrl+C dans la fenêtre pour l'arrêter).

## Mise à jour automatique du lundi (sans GitHub)

`installer-tache.ps1` a installé une tâche dans le **Planificateur de tâches Windows** : chaque lundi à 8 h (ou au
prochain démarrage si l'ordinateur était éteint), elle lance `mettre-a-jour.ps1`, qui :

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
  de 2025, n° 12, 19, 22 et 24 de 2026), calendrier officiel des nouveaux programmes (juillet 2026), circulaire du
  mouvement 2026 de la DSDEN du Bas-Rhin. Pour le Haut-Rhin, aucun texte officiel n'a été trouvé en ligne :
  l'information vient de sources syndicales, signalées comme telles.

## Installation sur un autre ordinateur

```powershell
py -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.\installer-tache.ps1
.\mettre-a-jour.ps1
```
