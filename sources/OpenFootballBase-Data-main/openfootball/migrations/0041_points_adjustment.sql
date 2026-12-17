-- Retraits de points d'un championnat (sanctions), absents des scores : le classement calculé d'après les matchs doit les appliquer.
CREATE TABLE points_adjustment (
  competition_code VARCHAR NOT NULL,
  season_label     VARCHAR NOT NULL,
  club_id          INTEGER NOT NULL,
  points           INTEGER NOT NULL,
  source_lang      VARCHAR NOT NULL,
  source_title     VARCHAR NOT NULL,
  PRIMARY KEY (competition_code, season_label, club_id)
);
