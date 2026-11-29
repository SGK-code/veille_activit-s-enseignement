# Classe clé en main (enseignant remplaçant) + veille Code du travail

## Espace enseignant remplaçant (premier degré)

L'accueil du site (`docs/index.html`) est un espace pour enseignant remplaçant en maternelle et en élémentaire :

| Page | Contenu | Où le modifier |
|---|---|---|
| **Activités** (`activites.html`) | 126 fiches clés en main pour tous les domaines des cycles 1, 2 et 3 (objectif, matériel, déroulement, différenciation, trace), filtrables par cycle, niveau et domaine, avec une page imprimable par fiche | `contenus/activites/cycle1.toml`, `cycle2.toml`, `cycle3.toml` |
| **Sur le web** (`sur-le-web.html`) | Les nouvelles activités publiées par des enseignants sur leurs blogs, trouvées automatiquement chaque semaine et classées par niveau et matière | liste des sites : `contenus/sources.toml` |
| **Programmes** (`programmes.html`) | Chaque programme en vigueur résumé, son calendrier d'application niveau par niveau (2024 → 2027) et un tableau « Ma classe aujourd'hui » | `contenus/programmes.toml` |
| **Circulaires** (`circulaires.html`) | Les textes officiels utiles, classés en *en vigueur*, *bientôt obsolètes*, *à venir* et *abrogés* | `contenus/circulaires.toml` |
| Accueil | Choix du cycle, nouveautés des blogs, prochains changements, liste « en arrivant dans une classe », activités flash | `contenus/kit.toml` |

Les classements (en vigueur, bientôt obsolète, à venir) sont **recalculés à partir des dates** à chaque génération :
inutile de les mettre à jour à la main. Un texte dont la fin est à moins d'un an passe en « bientôt obsolète ».
Quand un nouveau texte paraît (par exemple la circulaire de rentrée 2027), ajoute-le dans `contenus/circulaires.toml`.

**Découverte automatique sur le web.** Chaque lundi, GitHub Actions lance `python -m ecole.decouverte` : le script
lit le flux RSS public de chaque site de `contenus/sources.toml`, garde les articles des 12 derniers mois, écarte ce
qui vise le collège ou n'est pas pédagogique, devine le niveau et la matière, et enregistre le tout dans
`data/activites_web.json`. Le site affiche le titre, un court extrait et le lien vers l'auteur : les fiches restent sur
le site de leur auteur. Pour suivre un nouveau blog, ajoute un bloc `[[source]]` avec l'adresse de son flux
(souvent `https://adresse-du-blog/feed/`).

Commandes utiles (en local) :
```bash
python -m ecole.decouverte          # cherche les nouvelles activités et régénère le site
python -m ecole.decouverte --test   # même chose sans rien enregistrer
python -m ecole.site                # régénère seulement les pages enseignant
python -m veille.rebuild_site       # régénère tout le site (veille comprise)
pytest                              # vérifie aussi que les contenus sont bien saisis
```

Sources des programmes et circulaires : Bulletin officiel de l'Éducation nationale (BO n° 41 de 2024, n° 6 et 16 de
2025, n° 12, 19, 22 et 24 de 2026) et calendrier officiel des nouveaux programmes (juillet 2026). Les résumés ne
remplacent pas les textes : chaque fiche renvoie au texte officiel.

---

## Veille Code du travail (Légifrance + IA)

La veille juridique d'origine continue de fonctionner ; ses rapports sont sur la page `veille.html` du site.

Chaque lundi matin, ce projet fait le point sur la semaine écoulée :

1. **photographie le Code du travail** via l'API Légifrance (PISTE) et détecte les articles **créés, modifiés ou abrogés** depuis la semaine précédente, avec le texte avant/après ;
2. **annonce à l'avance les articles qui vont changer** (modification, création ou abrogation déjà publiée mais pas encore applicable), avec leur **date d'application exacte**, tient un **calendrier des échéances** et t'envoie un **rappel quelques jours avant** ;
3. **repère les nouveaux textes du Journal officiel** (lois, décrets, arrêtés) qui citent le Code du travail ;
4. fait **résumer** le tout par une IA gratuite (Mistral, Gemini ou OpenRouter), avec un niveau d'impact pour ton métier ;
5. publie un **rapport** (page web + flux RSS) et te l'envoie **par email**.

Le script calcule les différences, l'IA ne fait que résumer ce qu'on lui donne. Elle ne cherche rien elle-même : c'est ce qui rend les synthèses fiables.

```
GitHub Actions (chaque lundi, gratuit)
   │
   ├─ PISTE /consult/code/tableMatieres ──► diff des versions d'articles ─┐
   ├─ même table, à J+3 ans ─────────────► changements à venir + dates ───┤
   ├─ PISTE /search (JORF)  ─────────────► nouveaux textes au JO ─────────┤
   │                                                                      ▼
   │                                          IA (Mistral → Gemini en secours)
   │                                                                      ▼
   └─ commit data/veille.db + reports/*.md + docs/ ──► GitHub Pages + email
```

Coût : 0 €. Aucun serveur à maintenir.

---

## 1. Prérequis (≈ 20 min, une seule fois)

### a) Identifiants PISTE (Légifrance)
Tu en as sûrement déjà pour ton ancien script. Sinon :
1. Crée un compte sur **piste.gouv.fr**.
2. *Applications* > *Créer une application* (en **production**, pas en sandbox).
3. Dans l'application, coche l'API **Légifrance** et accepte les CGU.
4. Note le **client_id** et le **client_secret** (onglet *Authentification OAuth*).

> Une erreur 403 au premier test signifie presque toujours que l'étape 3 n'a pas été faite.

### b) Une clé d'IA gratuite (prends-en deux, ça sert de secours)
| Fournisseur | Où | Remarques |
|---|---|---|
| **Mistral** (recommandé) | console.mistral.ai → plan gratuit | Très bon en français juridique, hébergé en France. Vérification par téléphone. Les requêtes gratuites peuvent servir à entraîner leurs modèles. |
| **Gemini** (secours) | aistudio.google.com → *Get API key* | Gratuit sur les modèles Flash. Vérifie le nom exact du modèle dans AI Studio. |
| OpenRouter | openrouter.ai | Modèle `openrouter/free`. Limité à 50 requêtes/jour sans achat de crédits ; les modèles gratuits changent souvent. |

⚠️ **On n'envoie que des textes publics (JO, Code du travail).** Ne branche jamais de documents internes de ton employeur sur une offre gratuite.

---

## 2. Tester en local

```bash
cd veille-code-travail
py -m venv .venv
.venv\Scripts\Activate.ps1          # Windows : .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # Windows : copy .env.example .env
# remplis PISTE_CLIENT_ID, PISTE_CLIENT_SECRET, LLM_API_KEY dans .env

py -m veille.main --probe      # vérifie chaque brique
```

Le `--probe` doit afficher quelque chose comme :
```
1) OAuth + ping PISTE : pong
2) Table des matières : 11xxx articles en vigueur extraits
3) Article L1 : 1234 caractères, en vigueur le …, N version(s) listée(s)
4) Table des matières au 2029-… : 11xxx articles
   -> N article(s) qui vont changer d'ici là
   - L…. (modifié) : s'applique le 2027-01-01 — Loi n° …
5) Recherche JO ('code du travail', 14 derniers jours) : N résultat(s)
6) Texte JO … : NNNN caractères extraits
7) LLM (mistral-small-latest) : Bonjour…
```

Si une étape affiche 0 ou plante, les réponses brutes de l'API sont dans `data/debug/`. Le format de l'API Légifrance n'est pas toujours celui de la doc, et le code a été écrit pour tolérer des variations. Si ça coince, envoie-moi le message d'erreur et le début du fichier JSON concerné.

Premier vrai passage, avec un rattrapage du JO sur un mois :
```bash
python -m veille.main --since 2026-10-15 --no-email
```
Ouvre ensuite `docs/rapports/AAAA-MM-JJ.html` dans ton navigateur.

> **Le premier passage sert de photo de référence pour le Code** : les articles modifiés n'apparaissent qu'à partir du deuxième passage (la semaine suivante). Les changements à venir, eux, sont listés dès le premier passage. Les textes du JO, eux, apparaissent tout de suite.

Tests automatiques (sans réseau) : `pip install pytest && python -m pytest`

---

## 3. Automatiser sur GitHub (gratuit)

1. Crée un dépôt sur GitHub (ex. `veille-code-travail`). Il peut être public : tout ce qu'il contient est public, et les clés restent dans les Secrets. Un dépôt privé marche aussi (2 000 min d'Actions gratuites par mois, la veille en consomme ~2 par jour).
2. Pousse le code :
   ```bash
   git init && git add . && git commit -m "Veille Code du travail"
   git branch -M main
   git remote add origin https://github.com/TON-PSEUDO/veille-code-travail.git
   git push -u origin main
   ```
3. **Settings > Secrets and variables > Actions** :
   - onglet **Secrets** : `PISTE_CLIENT_ID`, `PISTE_CLIENT_SECRET`, `LLM_API_KEY`, `LLM_FALLBACK_API_KEY` (optionnel), `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_TO`
   - onglet **Variables** : `LLM_BASE_URL`, `LLM_MODEL`, `LLM_FALLBACK_BASE_URL`, `LLM_FALLBACK_MODEL`, `SMTP_HOST` (`smtp.gmail.com`), `SMTP_PORT` (`465`), `VEILLE_FOCUS`, `SITE_URL`
4. **Actions** > *Veille Code du travail* > **Run workflow** (tu peux remplir *since* pour le rattrapage).
5. **Settings > Pages** > *Deploy from a branch* > `main` / dossier `/docs`. Ton site sera sur `https://TON-PSEUDO.github.io/veille-code-travail/` (mets cette adresse dans la variable `SITE_URL`).

> **Dépôt privé :** GitHub Pages n'est pas disponible sur un dépôt privé avec un compte gratuit. Consulte alors le site en local avec `.\voir-site.ps1 -Maj` (récupère les derniers rapports puis ouvre `http://localhost:8000`). Pour régénérer l'accueil et le calendrier sans relancer de veille : `python -m veille.rebuild_site`.

Ensuite, ça tourne tout seul **chaque lundi vers 7 h 30** (8 h 30 en été). La base `data/veille.db` est enregistrée dans le dépôt après chaque passage. Le bouton *Run workflow* reste disponible pour lancer une veille à la main entre deux lundis.

Pour changer le rythme, modifie la ligne `cron` dans `.github/workflows/veille.yml` : `"23 6 * * 1"` = lundi, `"23 6 * * 5"` = vendredi, `"23 6 * * *"` = tous les jours, `"23 6 1 * *"` = le 1er du mois (dans ce dernier cas, mets `REMINDER_DAYS` à 31).

### Email via Gmail
Active la validation en deux étapes sur ton compte Google, puis crée un **mot de passe d'application** (myaccount.google.com > Sécurité > Mots de passe des applications). Mets ton adresse Gmail dans `SMTP_USER`, ce mot de passe dans `SMTP_PASSWORD`, et la ou les adresses de destination dans `MAIL_TO` (séparées par des virgules). L'email n'est envoyé que s'il y a du nouveau.

---

## 4. Les changements à venir : comment ça marche

À chaque passage, le script compare la table des matières du Code **à la date du jour** et **dans 3 ans**. Tout article dont la version diffère va changer. Pour chacun, il récupère la version future, dont la **date d'application vient directement de Légifrance** (ce n'est pas l'IA qui la déduit). Si une réforme se fait en plusieurs étapes (ex. une modification en 2027, puis une autre en 2028), chaque étape est annoncée séparément, avec son propre texte avant/après.

Ce que tu obtiens :
- **dans le rapport de la semaine**, une section « Changements à venir, nouvellement annoncés ». Chaque changement n'y apparaît qu'une fois, la semaine où il est détecté ;
- **une page `a-venir.html`** (lien depuis l'accueil du site) qui liste toutes les échéances par mois, mise à jour chaque jour, avec les 30 prochains jours surlignés ;
- **un rappel** dans le rapport et par email quand l'application tombe dans les `REMINDER_DAYS` jours qui suivent (14 par défaut). Avec un passage par semaine, tu es donc prévenu entre 1 et 2 semaines avant ;
- une fois la date passée, l'article apparaît dans « modifiés depuis la dernière veille » avec la mention « annoncé le … ».

Si une échéance est reportée ou annulée sur Légifrance, elle disparaît du calendrier et la nouvelle date est annoncée comme un nouveau changement.

> **Au premier passage**, tu reçois l'état des lieux complet de tout ce qui est déjà programmé sur 3 ans. Ça peut faire beaucoup d'articles d'un coup ; les suivants ne contiennent que les nouveautés.

**À vérifier avec `--probe`** (étape 4) : la ligne « N article(s) qui vont changer d'ici là ». S'il affiche 0 alors que des réformes sont en cours, c'est que l'API ignore les dates futures pour la table des matières. Dans ce cas, envoie-moi la sortie du probe et les fichiers `data/debug/toc.json` et `toc_futur.json`.

## 5. Réglages utiles

| Variable | Effet |
|---|---|
| `VEILLE_FOCUS` | Le public pour lequel l'IA évalue l'impact (ex. « le service formation d'un bailleur social »). |
| `JORF_PHRASES` | Expressions cherchées au JO, séparées par `\|` (ex. `code du travail\|formation professionnelle`). |
| `JORF_EXCLURE` | Titres ignorés (nominations, délégations de signature… déjà exclus par défaut). |
| `MAX_LLM_CALLS` | Plafond d'appels IA par passage (40 par défaut ; baisse-le si tu es sur OpenRouter gratuit). |
| `MAX_ARTICLE_CHANGES` | Nombre max d'articles détaillés (300 par défaut). Utile les jours de grosse réforme. |
| `FUTURE_HORIZON_DAYS` | Jusqu'où chercher les changements à venir (1095 jours = 3 ans ; 0 pour désactiver). |
| `RATTRAPAGE_A_VENIR` | Nombre d'échéances du calendrier encore sans résumé à résumer en plus à chaque passage (10 par défaut, les plus proches d'abord ; 0 pour désactiver). |
| `LLM_FALLBACK_MODEL` | Un ou plusieurs modèles séparés par des virgules (ex. `gemini-3.8-flash,gemini-3.5-flash,gemini-3.5-flash-lite`) : si l'un est saturé ou trop lent, le suivant prend le relais. |
| `REMINDER_DAYS` | Fenêtre des rappels en jours (14 par défaut ; 0 pour désactiver). Garde-la au moins égale à l'intervalle entre deux passages (7 pour une veille hebdomadaire), sinon des rappels tombent entre deux. |

Changer de modèle = changer `LLM_BASE_URL` / `LLM_MODEL`. N'importe quelle API compatible OpenAI fonctionne (Groq, Ollama local via `http://localhost:11434/v1`, etc.).

---

## 6. Limites à connaître

- **L'IA peut se tromper.** Chaque élément du rapport renvoie vers Légifrance : c'est la source qui fait foi.
- Les changements à venir ne sont visibles qu'une fois **intégrés par la DILA dans la version consolidée du Code**, en général quelques jours après la publication au JO. Le texte lui-même remonte dès sa publication dans la partie « Journal officiel ».
- Une date d'application qui dépend d'un futur décret (« au plus tard le… », « à une date fixée par décret ») n'est connue qu'une fois ce décret publié.
- Une renumérotation d'articles apparaît comme « abrogé » + « créé ».
- Si un article change deux fois dans la même semaine, seule sa dernière version est comparée à celle de la semaine précédente. Ce cas reste rare, et les changements annoncés à l'avance sont, eux, détaillés étape par étape.
- GitHub désactive les tâches planifiées d'un dépôt **public** inactif depuis 60 jours. Ici, le bot commite à chaque passage hebdomadaire (`data/last_run.txt`), ce qui garde le dépôt actif.

## 7. Pistes d'évolution
- **Conventions collectives** (fond `KALI` de la même API) : suivre la convention de ton employeur.
- **Jurisprudence** de la chambre sociale de la Cour de cassation (API Judilibre, aussi sur PISTE).
- Envoi sur **Teams** via un webhook entrant à la place, ou en plus, de l'email.
