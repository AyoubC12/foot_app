#!/usr/bin/env bash
# Passage QUOTIDIEN : les résultats. Saison en cours seulement, tous les championnats et coupes lisibles ; ne touche ni aux effectifs, ni aux joueurs.
# Repart de la dernière release, met à jour, contrôle, exporte et PUBLIE une release corrective `data-X.Y.(Z+1)` (le site se redéploie).
# Usage : scripts/daily_results.sh   (variables : REPO_DIR, NO_PULL=1, RESUME=1, PUBLISH=release|draft|none, défaut release)
set -euo pipefail
cd "${REPO_DIR:-$(cd "$(dirname "$0")/.." && pwd)}"
source scripts/lib_refresh.sh
refresh_pull "$@"
refresh_start daily

$OF matches --current-only || echo "matchs : échec ignoré (GitHub ou Wikipedia indisponible), table de la release précédente conservée"   # OpenFootball + Wikipedia, saison en cours
$OF topscorers --current-only || echo "buteurs : échec ignoré (Wikipedia indisponible), table de la release précédente conservée"          # classements des buteurs, saison en cours
$OF deductions --current-only || echo "retraits de points : échec ignoré, table de la release précédente conservée"                      # sanctions de la saison en cours
$OF enrich --what leaguelogos                          # noms et logos des compétitions que `matches` vient de créer
$OF audit                                               # un problème bloquant arrête avant l'export
# Le passage quotidien ne touche JAMAIS aux effectifs : on le vérifie (ALLOW_SQUAD_CHANGES=1 pour passer outre).
if [ -f data/work/squad.fingerprint ] && [ -z "${ALLOW_SQUAD_CHANGES:-}" ]; then
  [ "$(.venv/bin/python scripts/squad_fingerprint.py "$DB")" = "$(cat data/work/squad.fingerprint)" ] || { echo "les effectifs ont changé pendant le passage quotidien (ils ne doivent pas) : export refusé."; exit 1; }
fi
refresh_publish "Daily results" "Results, goalscorers and points deductions of the current season updated." \
  "Résultats du jour" "Résultats, buteurs et retraits de points de la saison en cours mis à jour."
