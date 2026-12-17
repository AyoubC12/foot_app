#!/usr/bin/env bash
# Passage PONCTUEL, à lancer à la main (jamais par le cron) : garde pour chaque joueur la meilleure photo libre parmi celles des infobox de toutes les langues
# (remplace une photo mal cadrée, en pied ou très large, par un portrait, ou une photo vraiment petite par une bien plus grande). Repart de la dernière release, met à jour, exporte et PUBLIE une release corrective `data-X.Y.(Z+1)`.
# Usage : scripts/best_photos.sh   (variables : REPO_DIR, NO_PULL=1, PUBLISH=release|draft|none défaut release)
# À relancer de temps en temps (une fois par saison suffit) : les passages quotidien et hebdomadaire ne changent plus une photo libre déjà publiée.
set -euo pipefail
cd "${REPO_DIR:-$(cd "$(dirname "$0")/.." && pwd)}"
source scripts/lib_refresh.sh
refresh_pull "$@"
refresh_start photos
$OF best-photos
$OF audit
refresh_publish "Best player photos" "A badly framed (full body, very wide) or really small free photo is replaced by a better one from the infoboxes of the languages read." \
  "Meilleures photos des joueurs" "Une photo libre mal cadrée (en pied, très large) ou vraiment petite est remplacée par une meilleure des infobox des langues lues."
