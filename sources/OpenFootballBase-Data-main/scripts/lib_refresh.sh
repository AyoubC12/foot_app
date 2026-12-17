# Étapes communes aux passages automatiques (`daily_results.sh`, `weekly_refresh.sh`) : à charger avec `source`, jamais à lancer seul.
# Un seul passage à la fois, quel qu'il soit : la base DuckDB n'a qu'un écrivain et les deux scripts publient chacun la release suivante.

OF=.venv/bin/openfootball
DB=data/work/openfootball.duckdb
export OPENFOOTBALL_CONTACT="https://github.com/florentfougeres/OpenFootballBase"

# Met le code à jour (git pull --ff-only) puis relance le script s'il a changé. Un échec (modifications locales, réseau) n'arrête rien.
refresh_pull() {
  if [ -z "${NO_PULL:-}" ]; then
    if git pull --ff-only; then NO_PULL=1 exec "$0" "$@"; else echo "ATTENTION : git pull impossible, passage fait avec le code en place ($(git log -1 --format=%h))"; fi
  fi
}

# Journal, verrou, dernière release, base reconstruite depuis elle (sauf RESUME=1 : on reprend la base de travail actuelle).
refresh_start() {
  local name="$1"
  mkdir -p data/work/logs dist
  exec > >(tee -a "data/work/logs/${name}_$(date +%Y%m%d).log") 2>&1
  LOCK=data/work/refresh.lock
  mkdir "$LOCK" 2>/dev/null || { echo "un autre passage est en cours (ou verrou périmé : rmdir $LOCK), abandon"; exit 0; }
  trap 'rmdir "$LOCK"' EXIT
  echo "##### début $(date +%FT%T)"
  LAST=$(gh release list --limit 1 --json tagName -q '.[0].tagName')
  mkdir -p /tmp/prev && gh release download "$LAST" --pattern "*-data.tar.gz" --dir /tmp/prev --clobber
  tar -xzOf /tmp/prev/*-data.tar.gz manifest.json > /tmp/prev/manifest.json
  # Une release d'avant la Data 1.22.0 n'a pas la clé « work » (mouvements, prêts, libellés…) : une base reconstruite depuis elle serait INCOMPLÈTE.
  grep -q '"work"' /tmp/prev/manifest.json || { echo "la release $LAST n'a pas de données de travail (clé work) : abandon."; exit 1; }
  if [ -z "${RESUME:-}" ]; then
    if [ -f "$DB" ]; then mv -f "$DB" data/work/openfootball.avant.duckdb; fi      # une seule copie de sécurité (la base d'avant), écrasée à chaque passage
    $OF restore-db --release "$LAST" --db "$DB"
    .venv/bin/python scripts/squad_fingerprint.py "$DB" > data/work/squad.fingerprint     # référence : les effectifs tels que la release les publie
  fi
}

# Export (refusé si une saison figée a changé) puis release corrective `data-X.Y.(Z+1)` ; le site se redéploie tout seul (notify-site.yml). PUBLISH=draft|none.
# $1 = titre court anglais, $2 = ligne anglaise, $3 = titre court français, $4 = ligne française.
refresh_publish() {
  mkdir -p /tmp/prev && gh release download "$LAST" --pattern "*-data.tar.gz" --dir /tmp/prev --clobber
  tar -xzOf /tmp/prev/*-data.tar.gz manifest.json > /tmp/prev/manifest.json
  rm -rf dist/data && $OF export --out dist/data --archive dist/openfootballbase-data.tar.gz --previous /tmp/prev/manifest.json
  if [ "${PUBLISH:-release}" != none ]; then
    local ma mi pa next draft=""
    IFS=. read -r ma mi pa <<<"${LAST#data-}"
    next="$ma.$mi.$((pa + 1))"
    printf '# Data %s — %s\n**%s**\nType: Patch release (data fixes)\n\n## Changed\n- %s\n\n---\n\n# Data %s — %s\n**%s**\nType : Correctif (corrections de données)\n\n## Modifié\n- %s\n' \
      "$next" "$(date +%F)" "$1" "$2" "$next" "$(date +%F)" "$3" "$4" > dist/notes.md
    if [ "${PUBLISH:-release}" = draft ]; then draft=--draft; fi
    gh release create "data-$next" dist/openfootballbase-data.tar.gz $draft --target main --title "Data $next" --notes-file dist/notes.md
  fi
  echo "##### fin $(date +%FT%T)"
}
