-- Les statistiques d'un joueur fusionnent plusieurs pages Wikipedia : une ligne de provenance par page qui y contribue.
-- (Sans `RENAME` : DuckDB garde l'ancien nom dans la clé étrangère de `player`.)
CREATE TEMP TABLE stat_source_old AS SELECT * FROM player_stat_source;
DROP TABLE player_stat_source;
CREATE TABLE player_stat_source (
  player_id      INTEGER NOT NULL REFERENCES player(id),
  source_title   VARCHAR NOT NULL,
  source_revid   BIGINT,
  club_rows      INTEGER NOT NULL,
  national_rows  INTEGER NOT NULL,
  lang           VARCHAR NOT NULL DEFAULT 'en',
  PRIMARY KEY (player_id, lang)
);
INSERT INTO player_stat_source SELECT player_id, source_title, source_revid, club_rows, national_rows, 'en' FROM stat_source_old;
DROP TABLE stat_source_old;
