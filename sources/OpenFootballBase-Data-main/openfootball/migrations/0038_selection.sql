-- Équipe nationale (l'équipe de France depuis 2000) lue sur la Wikipedia française : matchs, buteurs, joueurs entrés en jeu et listes de rassemblement.
CREATE TABLE selection_match (
  team           VARCHAR NOT NULL,          -- code FIFA de la sélection suivie : « FRA »
  match_date     DATE    NOT NULL,
  competition    VARCHAR,                   -- intitulé de la page : « Match amical », « Ligue des nations 2026-2027 - Journée 1 »
  opponent       VARCHAR NOT NULL,          -- nom français de l'adversaire
  opponent_flag  VARCHAR,                   -- code de drapeau
  at_home        BOOLEAN NOT NULL,          -- la sélection suivie est écrite en premier
  goals_for      INTEGER NOT NULL,
  goals_against  INTEGER NOT NULL,
  pens_for       INTEGER,
  pens_against   INTEGER,
  stadium        VARCHAR,
  referee        VARCHAR,
  players_source VARCHAR,                   -- « sheet » (feuille de match), « table » (temps de jeu), vide : joueurs inconnus
  source_title   VARCHAR NOT NULL,
  PRIMARY KEY (team, match_date)
);
CREATE TABLE selection_goal (
  team        VARCHAR NOT NULL,
  match_date  DATE    NOT NULL,
  seq         INTEGER NOT NULL,
  side        VARCHAR NOT NULL,             -- « for » | « against »
  player_name VARCHAR NOT NULL,
  player_qid  VARCHAR,
  minute      VARCHAR,
  kind        VARCHAR NOT NULL,             -- goal, penalty, own_goal
  PRIMARY KEY (team, match_date, seq)
);
CREATE TABLE selection_appearance (
  team         VARCHAR NOT NULL,
  match_date   DATE    NOT NULL,
  player_name  VARCHAR NOT NULL,
  player_qid   VARCHAR,
  player_title VARCHAR NOT NULL,            -- titre de sa page française
  started      BOOLEAN,                      -- vide : on sait qu'il a joué, pas s'il a commencé
  minute       VARCHAR,                     -- feuille de match : entrée en jeu ; tableau : minutes jouées
  captain      BOOLEAN NOT NULL,
  PRIMARY KEY (team, match_date, player_title)
);
CREATE TABLE selection_callup (
  team         VARCHAR NOT NULL,
  list_date    DATE    NOT NULL,            -- date du premier match du rassemblement
  player_name  VARCHAR NOT NULL,
  player_qid   VARCHAR,
  player_title VARCHAR NOT NULL,
  shirt_number INTEGER,
  position     VARCHAR,                     -- GK, DF, MF, FW
  caps         INTEGER,
  goals        INTEGER,
  club_name    VARCHAR,
  PRIMARY KEY (team, list_date, player_title)
);
