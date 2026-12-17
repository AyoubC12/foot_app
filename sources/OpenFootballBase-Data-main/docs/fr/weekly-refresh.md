# Mises à jour automatiques : résultats (quotidien), effectifs et joueurs (hebdomadaire)

[English](../en/weekly-refresh.md)

Deux scripts, à lancer sur un serveur (cron). Chacun repart de la **dernière release publiée** et en **publie la suivante** (version corrective `data-X.Y.(Z+1)`), puis le site se redéploie tout seul (`notify-site.yml`, jeton `SITE_DEPLOY_TOKEN` : voir [publishing-a-release.md](publishing-a-release.md)). Un verrou commun (`data/work/refresh.lock`) empêche deux passages simultanés (DuckDB n'a qu'un écrivain) : si l'un tourne, l'autre s'arrête sans rien faire. Journaux : `data/work/logs/daily_AAAAMMJJ.log` et `weekly_AAAAMMJJ.log`.

## Quotidien : `scripts/daily_results.sh` (résultats)

Seulement la **saison en cours**, pour tous les championnats et coupes lisibles. Il ne touche ni aux effectifs ni aux joueurs (il le vérifie : l'empreinte des effectifs ne doit pas changer, sinon l'export est refusé ; `ALLOW_SQUAD_CHANGES=1` pour passer outre).

1. met d'abord son code à jour (`git pull --ff-only`, puis relance si besoin ; `NO_PULL=1` pour s'en passer). Si la mise à jour est impossible, le journal le dit et le passage continue avec le code en place ;
2. reconstruit la base de travail depuis la dernière release (`restore-db`) ; l'ancienne base est déplacée dans `data/work/openfootball.avant.duckdb` (une seule copie, écrasée à chaque passage) ;
3. `matches --current-only` : relit la saison en cours chez OpenFootball (`football.json` et les dépôts texte), puis Wikipedia **à chaque appel** : scores de tous les championnats de `openfootball/wikiresults.py` (les cinq grands, les divisions 2, la Belgique, les Pays-Bas, la Turquie, le Portugal, la Grèce, l'Autriche, la Russie, la Suisse, la Pologne, la Tchéquie, le Danemark, la Suède, la Norvège, le Brésil, l'Argentine, le Japon, la Chine… ; un championnat dont la page de saison n'a pas de matrice de résultats n'est pas lu), buteurs et cartons des cinq grands, coupes d'Europe, coupes nationales. Un score déjà là n'est jamais écrasé ; un échec réseau est toléré (la table précédente est conservée) ;
4. `topscorers --current-only` (classements des buteurs), `deductions --current-only` (retraits de points), `enrich --what leaguelogos` (noms et logos des compétitions créées), `audit` (un problème bloquant arrête le script avant l'export) ;
5. exporte avec `--previous` (refusé si une saison figée a changé) et publie.

```cron
0 5 * * * /home/USER/OpenFootballBase-Data/scripts/daily_results.sh
```

## Hebdomadaire : `scripts/weekly_refresh.sh` (effectifs et joueurs)

1. met d'abord son code à jour et reconstruit la base depuis la dernière release, comme le quotidien ;
2. **effectifs de la saison en cours (mercato)**, pages Wikipedia relues (jamais le cache) : `backfill --season Y --open --fresh` (championnats du périmètre), `complete-clubs --refresh --fresh` (clubs étrangers vus en coupe d'Europe), `transfers --fresh` (arrivés, partis, prêts), `reconcile --names --wikidata` (un joueur = un QID), `clean-squads` (départs restés listés). Les saisons figées ne sont jamais touchées (garde) ;
3. **joueurs** : `careers` (parcours des nouveaux joueurs), `careers --active --fresh` (infobox de carrière et profil des joueurs encore en activité, relus), `careers-i18n --active --fresh` (les mêmes joueurs : chiffres, profil et photo libre des infobox fr, de, it, pt, es, nl, tr quand ils comblent un vide ou sont plus complets), `stats --active --fresh` (tableaux « Career statistics ») ;
4. `enrich --what players careerclubs labels imagecheck clubfacts playerids` (retire les photos de joueurs supprimées de Wikimedia, **tous les fichiers à chaque passage** ; ne touche jamais aux clubs : logo, couleurs et nom sont figés), `coaches` (Wikidata), `clubstats --current-only` (statistiques des pages club, cinq grands), `selection --fresh` (équipe de France), `teams --fresh` (fiches des sélections), `matches --fresh-seasons 2` (filet, voir plus bas), `players-data` (taille et lieu de naissance d'OpenFootball) ; l'échec d'une de ces sources est toléré (la table précédente est conservée) ; Puis `transfer-lists` (listes de transferts de 21 pays : mouvements et prix ; les fenêtres de la saison en cours et de la précédente sont relues ; un échec est ignoré et la table précédente conservée).
5. `progress`, `audit` (un problème bloquant, un doublon d'effectif par exemple, arrête le script avant l'export), exporte avec `--previous` et publie.

Les résultats sont le travail du quotidien ; l'hebdomadaire ne fait que `matches --fresh-seasons 2` en filet (les deux dernières saisons relues en entier : la saison qui vient de finir, les tournois). Cron : le quotidien à 5 h, l'hebdomadaire le lundi à 1 h ; s'ils se chevauchent, le second s'arrête sans rien faire (verrou) et reprend au passage suivant.

```cron
0 1 * * 1 /home/USER/OpenFootballBase-Data/scripts/weekly_refresh.sh
```

Variables : `REPO_DIR`, `NO_PULL=1`, `RESUME=1` (reprend un passage interrompu sur la base actuelle, sans relire effectifs et joueurs), `RESUME=export` (saute à l'audit et à l'export, hebdomadaire), `PUBLISH=release|draft|none` (défaut `release` ; `draft` crée un brouillon à publier à la main avec `gh release edit data-X.Y.Z --draft=false` ; `none` s'arrête après l'export).

## Installation sur le serveur (Ubuntu)

```bash
git clone https://github.com/florentfougeres/OpenFootballBase-Data && cd OpenFootballBase-Data
python3 -m venv .venv && .venv/bin/pip install -e .
gh auth login        # jeton aux droits minimaux pour créer des releases ; à garder hors du dépôt
crontab -e           # puis ajouter les deux lignes ci-dessus
```

## Publication

Par défaut la release est **publiée** et le site redéployé (le contrôle `--previous` refuse d'abord un mauvais export). Les notes sont courtes et décrivent le passage (résultats du jour, ou effectifs et joueurs) ; ajoutez l'entrée du journal à la main quand quelque chose de notable change. Le premier passage sur un serveur neuf est long (cache vide) ; les suivants relisent peu.
