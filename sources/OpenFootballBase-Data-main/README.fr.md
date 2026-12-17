<p align="center"><img src="docs/images/logo.svg" alt="OpenFootballBase" width="88"></p>

<h1 align="center">OpenFootballBase</h1>

<p align="center">
  <strong>Une base ouverte de football, saison par saison : effectifs des clubs, carrières et statistiques des joueurs, résultats, palmarès et sélections.</strong><br>
  Construite à partir de Wikipedia, de Wikidata et des données ouvertes OpenFootball.
</p>

<p align="center">
  <a href="https://florentfougeres.github.io/OpenFootballBase/">Site</a> ·
  <a href="https://github.com/florentfougeres/OpenFootballBase-Data/releases/latest">Télécharger les données</a> ·
  <a href="docs/README.md">Documentation</a> ·
  <a href="README.md">English</a>
</p>

<p align="center">
  <a href="https://github.com/florentfougeres/OpenFootballBase-Data/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/florentfougeres/OpenFootballBase-Data/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="Code : MIT" src="https://img.shields.io/badge/code-MIT-blue.svg"></a>
  <img alt="Données : CC BY-SA 4.0" src="https://img.shields.io/badge/donn%C3%A9es-CC%20BY--SA%204.0-lightgrey.svg">
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-3776ab.svg">
</p>

---

## En bref

- **Des effectifs saison par saison, de 2000/01 à 2026/27**, avec numéro, poste, nationalité et âge, pour 21 championnats de première et deuxième division et les clubs des coupes continentales.
- **Des fiches joueur** : frise de carrière, clubs, prêts, sélections nationales, date et lieu de naissance, et, pour environ 31 000 joueurs, des **statistiques de carrière** par club, saison, compétition et sélection.
- **Des matchs** : environ 190 000 résultats, avec les buteurs quand la source les donne, et des classements calculés à partir d'eux.
- **Un palmarès** : les vainqueurs de 118 compétitions saison par saison, les titres des clubs, les titres des joueurs avec l'effectif listé, les meilleurs buteurs et les classements du **Ballon d'Or**.
- **Sélections et entraîneurs** : les pages de 230 équipes nationales, les listes des tournois, et les entraîneurs des clubs et des sélections.
- **Des données ouvertes et réutilisables** : fichiers Parquet publiés à chaque [release](https://github.com/florentfougeres/OpenFootballBase-Data/releases), lisibles avec DuckDB, pandas, Polars ou tout lecteur Parquet.
- **Traçables** : les effectifs lus sur une page citent cette page Wikipedia et sa révision. Les effectifs reconstitués quand aucune page ne les donne sont marqués `inferred`, et ce qui manque est listé.
- **Un site statique bilingue** (français / anglais) qui interroge les fichiers Parquet directement dans le navigateur avec DuckDB-WASM : sans serveur, sans analytique, sans cookies.
- **Un pipeline Python** qui collecte et contrôle le tout, développé avec Claude Code.

## Les données en chiffres

| | |
|---|---|
| Saisons | 27 (2000/01 → 2026/27) |
| Clubs avec saisons | 2 822 (et 43 637 fiches de clubs du monde, avec logo, stade et couleurs) |
| Club-saisons | 26 674 |
| Joueurs | 90 627 |
| Lignes d'effectif | 322 108 (dont 17 874 `inferred`) |
| Lignes de carrière | 511 479 |
| Compétitions | 151 (championnats, coupes nationales et coupes continentales) |
| Matchs | 191 238, dans 80 compétitions |

Chiffres de Data 1.42.1. L'état de chaque championnat et de chaque saison est dans [PROGRESS.md](PROGRESS.md).

## Couverture

Tous les championnats n'ont pas la même profondeur. Il y a trois niveaux.

| Niveau | Ce que vous obtenez | Où |
|---|---|---|
| **Effectifs de championnat** | Effectifs lus sur les pages Wikipedia « saison du club », dans la langue du pays d'abord, puis en anglais et dans d'autres langues ; prêts recoupés entre clubs | 21 championnats, listés ci-dessous |
| **Effectifs des clubs de coupes continentales** | Effectifs de beaucoup de clubs vus en coupes continentales | environ 75 pays de plus |
| **Listes de clubs** | La première division et ses clubs saison par saison ; pas encore d'effectifs de championnat, seulement ceux des clubs de coupes continentales | 20 pays : Mexique, Japon, Australie, Chine, Corée du Sud, Colombie, Équateur, Chili, Égypte, Pérou, Maroc, Afrique du Sud, Qatar, Émirats arabes unis, Paraguay, Uruguay, Bolivie, Algérie, Vietnam, Tunisie |

**Coupes continentales** : Ligue des champions de l'UEFA (depuis 2000/01), Ligue Europa et Ligue Conférence, **Copa Libertadores**, **Ligue des champions de la CAF** et **Ligue des champions de l'AFC**, avec les participants et, pour beaucoup de clubs, les effectifs ([guide](docs/fr/continental-cups.md)).

<details>
<summary><strong>Les 21 championnats avec effectifs</strong></summary>

| Championnat | Pays | Saisons | Effectifs / club-saisons |
|---|---|---|---|
| Premier League (`ENG-PL`) | Angleterre | 2000/01 → 2026/27 | 540 / 540 |
| Championship (`ENG-CH`) | Angleterre | 2000/01 → 2026/27 | 643 / 648 |
| La Liga (`ESP-LL`) | Espagne | 2000/01 → 2026/27 | 529 / 540 |
| Segunda División (`ESP-SD`) | Espagne | 2000/01 → 2026/27 | 416 / 594 |
| Serie A (`ITA-SA`) | Italie | 2002/03 → 2026/27 | 495 / 496 |
| Serie B (`ITA-SB`) | Italie | 2000/01 → 2026/27 | 554 / 571 |
| Bundesliga (`DEU-BL`) | Allemagne | 2000/01 → 2026/27 | 483 / 486 |
| 2. Bundesliga (`DEU-B2`) | Allemagne | 2000/01 → 2026/27 | 461 / 485 |
| Ligue 1 (`FRA-L1`) | France | 2000/01 → 2026/27 | 521 / 528 |
| Ligue 2 (`FRA-L2`) | France | 2000/01 → 2026/27 | 420 / 534 |
| Pro League (`BEL-PL`) | Belgique | 2000/01 → 2026/27 | 246 / 447 |
| Primeira Liga (`PRT-PL`) | Portugal | 2000/01 → 2026/27 | 251 / 454 |
| Eredivisie (`NLD-ED`) | Pays-Bas | 2000/01 → 2026/27 | 377 / 469 |
| Süper Lig (`TUR-SL`) | Turquie | 2001/02 → 2026/27 | 278 / 465 |
| Super League (`CHE-L1`) | Suisse | 2000/01 → 2026/27 | 180 / 286 |
| Eliteserien (`NOR-L1`) | Norvège | 2000 → 2026 | 177 / 411 |
| Premier-Liga (`RUS-L1`) | Russie | 2000/01 → 2026/27 | 194 / 432 |
| MLS (`USA-MLS`) | États-Unis (clubs canadiens inclus) | 2010 → 2026 | 366 / 399 |
| Saudi Pro League (`SAU-PL`) | Arabie saoudite | 2010/11 → 2026/27 | 121 / 133 |
| Série A (`BRA-SA`) | Brésil | 2010 → 2026 | 187 / 341 |
| Primera División (`ARG-PD`) | Argentine | 2010 → 2026 | 206 / 435 |

« Effectifs » compte les club-saisons qui ont un effectif ; les autres sont listées dans la page *Couverture* du site.
</details>

Un effectif est **l'union des instantanés publiés sur les pages Wikipedia** d'une saison de club, dans les langues lues pour ce pays, pour être le plus complet possible. Les prêts, les dates limites et les licences sont expliqués dans le [dictionnaire de données](docs/fr/data-model.md) et sur la page *À propos* du site.

## Utiliser les données

Chaque release publie une archive, `openfootballbase-data.tar.gz`, qui contient les fichiers Parquet, un `manifest.json` (avec le SHA-256 de chaque fichier) et `SCHEMA.md`, le dictionnaire de données.

```bash
gh release download --repo florentfougeres/OpenFootballBase-Data --pattern "*-data.tar.gz"
mkdir data && tar -xzf openfootballbase-data.tar.gz -C data
```

Interrogez-les avec DuckDB :

```sql
-- L'effectif d'Arsenal en 2024/25
SELECT shirt_number, player, position, nationality
FROM read_parquet('data/squad/2024-25.*.parquet')
WHERE club = 'Arsenal F.C.'
ORDER BY shirt_number;
```

Tables principales :

- Clubs et effectifs : `club`, `competition`, `competition_club`, `season`, `country`, `squad` (un fichier par saison), `club_season`, `known_gap`
- Joueurs : `player_profile`, `birth`, `career`, `national`, `stat_club`, `stat_national`
- Matchs et palmarès : `match`, `match_goal`, `winner`, `top_scorer`, `award`
- Sélections et entraîneurs : `national_team`, `national_team_squad`, `coach`

Colonnes, clés et précautions de chaque table : [docs/fr/data-model.md](docs/fr/data-model.md).

Pour reconstituer la base DuckDB de travail complète depuis une release, sans relancer le pipeline : `openfootball restore-db --release latest` ([guide](docs/fr/restoring-a-database.md)).

## Lancer le pipeline

Prérequis : **Python ≥ 3.11**, **git**, et la CLI `gh` pour publier.

```bash
git clone https://github.com/florentfougeres/OpenFootballBase-Data.git && cd OpenFootballBase-Data
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
source .venv/bin/activate                       # la commande `openfootball` devient disponible
export OPENFOOTBALL_CONTACT="https://github.com/vous/votre-fork"   # ajouté au User-Agent envoyé à Wikipedia/Wikidata (obligatoire)
pytest -q
```

La base de travail est `data/work/openfootball.duckdb` (locale, hors git, environ 350 Mo). Les caches de téléchargement sont dans `cache/` (hors git ; à conserver, ils rendent les relances rapides).

```bash
# 1. Mettre à jour la saison en cours (ou en ajouter une) : sauvegarde, backfill, rattachement, carrières, âges, export
tools/refresh.sh --open-season 2026 2026

# 2. Publier les données et le site, voir docs/fr/publishing-a-release.md (le site est dans le dépôt OpenFootballBase)
openfootball export --out dist/data --archive dist/openfootballbase-data.tar.gz --previous manifest-precedent.json
gh release create data-X.Y.Z dist/openfootballbase-data.tar.gz --target main --title "Data X.Y.Z" --notes "…"
```

Les releases s'appellent `Data X.Y.Z` et ont pour tag `data-X.Y.Z` ([versionnage sémantique](https://semver.org/lang/fr/) : un nouveau championnat ou une nouvelle table est une version mineure, une correction de données un correctif, un changement de schéma incompatible une version majeure). Le site (dépôt [OpenFootballBase](https://github.com/florentfougeres/OpenFootballBase)) se redéploie tout seul quand une release est publiée (`notify-site.yml`).

## Le site

Le site est une application Svelte statique dans son propre dépôt, [OpenFootballBase](https://github.com/florentfougeres/OpenFootballBase) : elle lit les fichiers Parquet de la dernière release dans le navigateur avec DuckDB-WASM (pas de serveur, pas de cookies). Site en ligne : <https://florentfougeres.github.io/OpenFootballBase/>.

## Documentation

La documentation existe en français et en anglais ([index](docs/fr/README.md)). Chaque page existe dans les deux langues.

| Je veux… | Guide |
|---|---|
| Commencer, quel que soit mon objectif | [Prise en main](docs/fr/getting-started.md) |
| Ajouter une saison, un championnat ou un pays, valider un trou, figer une saison | [Ajouter des clubs et des saisons](docs/fr/adding-clubs-and-seasons.md) |
| Ajouter des coupes d'Europe ou des coupes continentales | [Coupes d'Europe](docs/fr/european-cups.md) · [Coupes continentales](docs/fr/continental-cups.md) |
| Mettre à jour carrières et sélections des joueurs | [Mettre à jour les joueurs](docs/fr/update-players.md) |
| Mettre à jour la saison en cours (mercato) | [Mettre à jour la saison en cours](docs/fr/update-current-season.md) |
| Connaître toutes les commandes | [Commandes](docs/fr/commands.md) |
| Publier une release et déployer le site | [Publier une release](docs/fr/publishing-a-release.md) |
| Comprendre les tables Parquet | [Modèle de données](docs/fr/data-model.md) |
| Résoudre un problème | [Dépannage](docs/fr/troubleshooting.md) |

Voir aussi : [architecture](docs/fr/architecture.md) · [FAQ](docs/fr/faq.md) · [sécurité](docs/fr/security.md) · [journal de conception](docs/fr/spec.md) · [feuille de route](docs/fr/roadmap.md) · [journal des changements](docs/fr/changelog.md) · [PROGRESS.md](PROGRESS.md) (état généré).

## Organisation du dépôt

```
openfootball/   pipeline Python : sources/ (Wikipedia, Wikidata), parse/ (analyseurs), scopes/ (un TOML par pays),
                migrations/ (schéma DuckDB), effectifs, carrières, statistiques, matchs, palmarès, sélections, export, CLI
tools/          refresh.sh (mise à jour complète) ; world_clubs/ (extraction Wikidata des clubs du monde)
scripts/        daily_results.sh (cron quotidien : résultats) et weekly_refresh.sh (cron hebdomadaire : effectifs et joueurs) ; chacun publie une release
data/source/    clubs_football.csv (clubs du monde importés dans la base)
docs/           guides d'exploitation         tests/  tests et fixtures wikitext
```

## Sources, licences et limites

- **Sources** :
  - [Wikipedia](https://www.wikipedia.org), en plusieurs langues (CC BY-SA 4.0) : effectifs, carrières, statistiques, palmarès, sélections, une partie des résultats de matchs. Les effectifs lus sur une page la citent, avec sa révision.
  - [Wikidata](https://www.wikidata.org) (CC0) : identités, dates de naissance, fiches des clubs, palmarès, entraîneurs.
  - [OpenFootball](https://github.com/openfootball) (domaine public) : résultats, buteurs et calendriers des matchs ; certaines tailles et lieux de naissance.
- **Code** : [MIT](LICENSE). **Données** : dérivées en grande partie de Wikipedia, donc partagées sous **CC BY-SA 4.0** avec attribution aux contributeurs de Wikipedia.
- **Logos et photos** : images Wikimedia, les logos étant souvent non libres : ils sont affichés à titre d'illustration et ne font pas partie de la licence des données.
- **Limites** : les données valent ce que valent les pages dont elles viennent, et les scripts peuvent les lire de travers. La couverture varie selon le championnat et l'année, et la saison en cours change avec le mercato. Les effectifs qu'aucune page ne donne sont parfois reconstitués à partir de la saison précédente et des transferts, ou des carrières, et marqués `inferred`.

## Contribuer

Les issues et pull requests sont les bienvenues, surtout pour de nouveaux pays (un périmètre est un petit fichier TOML, voir [le guide](docs/fr/adding-clubs-and-seasons.md)), des corrections d'analyseurs pour de nouvelles mises en page, et des corrections de données (à faire de préférence à la source, sur Wikipedia ou Wikidata). Lancez `pytest -q` avant d'ouvrir une pull request. Toute modification de la documentation se fait en **anglais et en français** ([guide de contribution](docs/fr/contributing.md)).
