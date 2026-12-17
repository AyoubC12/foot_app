-- Statistiques des joueurs lues sur les pages « saison du club » : une seconde source, consolidée à l'export avec les pages des joueurs (`player_stat_club`).
CREATE TABLE club_season_stat (
  player_id         INTEGER NOT NULL,
  club_id           INTEGER NOT NULL,
  season_label      VARCHAR NOT NULL,
  competition_group VARCHAR NOT NULL,
  apps              INTEGER NOT NULL,
  goals             INTEGER,
  assists           INTEGER,
  source_lang       VARCHAR NOT NULL,
  source_title      VARCHAR NOT NULL,
  PRIMARY KEY (player_id, club_id, season_label, competition_group)
);
