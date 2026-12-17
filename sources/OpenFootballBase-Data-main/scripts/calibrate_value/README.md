# Calibration de la valeur en euros (local)

Recale les coefficients de `openfootball/valuation.py` sur les valeurs de marché de Transfermarkt. Les données Transfermarkt ne sont ni versionnées ni
redistribuées : elles servent à ajuster quelques dizaines de coefficients et un écart moyen par club et par saison (`openfootball/data/club_value_effect.csv`, un nombre
par club-saison, jamais une valeur de joueur) ; les valeurs elles-mêmes ne sont jamais copiées dans la base.

1. Télécharger `players.csv` et `player_valuations.csv` du jeu « player-scores » (dcaribou) dans `$VALUE_CALIBRATION_DIR/tm/`.
2. `VALUE_CALIBRATION_DIR=... python scripts/calibrate_value/1_build.py` : rapproche les joueurs (nom + date de naissance) et prend la valeur Transfermarkt la plus proche de la fin de saison.
3. `VALUE_CALIBRATION_DIR=... python scripts/calibrate_value/2_fit.py 0.3 all` (poids exp(0,3 x log valeur), jeu de variables `all`) : régression (équations normales, sans numpy), test sur 20 % des joueurs, écrit `beta_all_0.3.json`. Avec `CLUB_EFFECT_OUT=openfootball/data/club_value_effect.csv WORK_DB=data/work/openfootball.duckdb`, écrit aussi l'effet club-saison.
4. `VALUE_CALIBRATION_DIR=... python scripts/calibrate_value/3_apply.py 0.3 all` : reporte VALUE_COEF, YEAR_EFFECT, STAGE2 et les expressions dans `valuation.py` ; relancer `values`.

Dernière calibration (132 846 couples joueur-saison, 17 703 joueurs, 2003 à 2025) : sur le test (joueurs jamais vus), erreur médiane x1,5 sur le log (x1,4 au-dessus de 30 M€) avec l'effet club ;
R² 0,75 sans lui. Variables : niveau et force du championnat, matchs, buts et passes, âge, poste, Europe, sélections, titres, notoriété (éditions Wikipedia), étoffe du club.
Essayés sans gain : résultats de l'équipe (points et différence de buts), prestige UEFA détaillé, interactions poste x club.
