-- Effectifs des Coupes du monde et des Euros : un joueur par sélection et par édition, tels que la page « squads » les donne.
CREATE TABLE tournament_squad (
  competition_code VARCHAR NOT NULL,          -- « OF:worldcup », « OF:euro »
  season_label     VARCHAR NOT NULL,          -- « 1998 »
  team_name        VARCHAR NOT NULL,          -- nom anglais de la sélection
  shirt_number     INTEGER,
  position         VARCHAR,                   -- GK, DF, MF, FW
  player_name      VARCHAR NOT NULL,
  player_link      VARCHAR,                   -- titre de sa page anglaise
  player_qid       VARCHAR,
  birth_date       DATE,
  caps             INTEGER,                   -- sélections avant le tournoi
  goals            INTEGER,
  club_name        VARCHAR,
  club_link        VARCHAR,
  captain          BOOLEAN NOT NULL DEFAULT FALSE,
  PRIMARY KEY (competition_code, season_label, team_name, player_name)
);
