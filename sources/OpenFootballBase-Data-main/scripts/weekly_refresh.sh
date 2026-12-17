#!/usr/bin/env bash
# Passage HEBDOMADAIRE : les effectifs (mercato) et les joueurs (infobox de carrière, tableaux de statistiques). Les résultats sont le travail du passage quotidien
# (`scripts/daily_results.sh`) ; le passage hebdomadaire n'en relit que les deux dernières saisons, en filet. Repart de la dernière release, met à jour, contrôle, exporte et PUBLIE une release corrective `data-X.Y.(Z+1)` (le site se redéploie).
# Usage : scripts/weekly_refresh.sh   (variables : REPO_DIR, NO_PULL=1, RESUME=1 reprend un passage interrompu sur la base actuelle sans relire effectifs et joueurs,
#         RESUME=export saute à l'audit et à l'export, PUBLISH=release|draft|none défaut release ; draft = brouillon à publier à la main)
set -euo pipefail
cd "${REPO_DIR:-$(cd "$(dirname "$0")/.." && pwd)}"
source scripts/lib_refresh.sh
refresh_pull "$@"
refresh_start weekly

if [ -z "${RESUME:-}" ]; then
  YEAR=$(.venv/bin/python -c "from openfootball.matches import current_start_year; print(current_start_year())")
  # 1. Effectifs de la saison en cours (mercato) : pages Wikipedia relues, jamais le cache. Les saisons figées ne sont pas touchées (garde).
  $OF backfill --season "$YEAR" --open --fresh                  # effectifs des championnats du périmètre
  $OF complete-clubs --season "$YEAR" --refresh --fresh         # clubs étrangers de la saison (vus en coupe d'Europe)
  $OF transfers --fresh --season "$YEAR"                        # arrivés / partis en cours de saison, prêts
  $OF reconcile --names --wikidata                              # un joueur = un QID (obligatoire après backfill)
  $OF clean-squads                                              # départs restés listés dans l'effectif
  # 2. Joueurs
  $OF careers                                                   # parcours et sélections des nouveaux joueurs
  $OF careers --active --fresh                                  # infobox de carrière + profil des joueurs encore en activité, relus
  $OF careers-i18n --active --fresh || echo "infobox des autres langues : échec ignoré, chiffres anglais conservés"   # fr, es (tous), pt, de, it (joueurs du pays) : chiffres, profil, photo libre ; le plus complet gagne, rien n'est retiré
  $OF stats --active --fresh --cache cache/wikipedia_stats_v2   # tableaux « Career statistics » des joueurs en activité, relus
fi

if [ "${RESUME:-}" != export ]; then
  $OF enrich --what players careerclubs labels imagecheck clubfacts playerids    # liens, âges, clubs de carrière, libellés, photos supprimées de Wikimedia (tous les fichiers), infos clubs
  $OF coaches || echo "entraîneurs : échec ignoré (Wikidata indisponible), table de la release précédente conservée"
  $OF clubstats --current-only || echo "stats des pages club : échec ignoré, table de la release précédente conservée"           # matchs, buts, passes de la saison, consolidés à l'export
  $OF selection --fresh || echo "équipe de France : échec ignoré, tables de la release précédente conservées"
  $OF teams --fresh || echo "sélections : échec ignoré, tables de la release précédente conservées"                            # classement FIFA, palmarès, effectifs des sélections
  $OF matches --fresh-seasons 2 || echo "matchs : échec ignoré, table de la release précédente conservée"                      # filet : les deux dernières saisons relues en entier (la saison qui vient de finir, tournois), en plus du quotidien
  $OF players-data || echo "joueurs OpenFootball : échec ignoré, table de la release précédente conservée"                      # taille et lieu de naissance manquants
  # Cartes et valeurs : recalculées sur les effectifs et statistiques à jour (sans cela la release perdrait les tables `player_rating` et `player_value`)
  $OF uefa-ranking || echo "classement UEFA : échec ignoré, celui de la release précédente est conservé"
  $OF sitelinks || echo "notoriété : échec ignoré (Wikidata indisponible), les nouveaux joueurs seront évalués sans ce signal"   # reprenable : seuls les nouveaux joueurs sont relus
  $OF transfer-lists || echo "listes de transferts : échec ignoré (Wikipedia indisponible), table de la release précédente conservée"   # mouvements et prix (21 pays)
  $OF ratings                                                   # cartes des joueurs (note, palier, poste, sélections, palmarès)
  $OF values                                                    # valeur estimée par joueur et par saison
fi
$OF progress
$OF audit                                                       # cohérence de toute la base : un problème bloquant (doublon d'effectif, par exemple) arrête avant l'export
refresh_publish "Weekly refresh" "Squads of the current season (transfers, loans), career infobox and statistics of active players re-read." \
  "Mise à jour hebdomadaire" "Effectifs de la saison en cours (transferts, prêts), infobox de carrière et statistiques des joueurs en activité relus."
