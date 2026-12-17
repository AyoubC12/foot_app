-- Classement UEFA des associations (somme des cinq dernières saisons) : sert de niveau sportif des championnats européens (`uefa-ranking`).
CREATE TABLE uefa_country_coefficient (
  country_code VARCHAR PRIMARY KEY,   -- code interne du pays (ENG, DEU, FRA…)
  rank         INTEGER NOT NULL,
  coefficient  DOUBLE NOT NULL,
  as_of        VARCHAR              -- date de la page lue
);
-- Indice de valeur d'un joueur pour une saison, calculé par `values` (voir openfootball/valuation.py). Recalculé à chaque passage, jamais saisi.
CREATE TABLE player_value (
  player_id       BIGINT NOT NULL,
  season          VARCHAR NOT NULL,   -- « 2015–16 » : l'indice utilise cette saison et la précédente
  value_index     INTEGER NOT NULL,   -- 1 à 100 : la valeur estimée sur une échelle logarithmique (100 = 200 M€)
  age             DOUBLE,             -- à la fin de la saison
  position        VARCHAR,
  international   BOOLEAN,            -- au moins une sélection A (aujourd'hui : la date de la première n'est pas connue)
  level_recent    DOUBLE,             -- niveau sportif moyen des matchs de la saison (0 à 1)
  apps_recent     INTEGER,
  goals_recent    INTEGER,
  club_europe     DOUBLE,             -- part des cinq saisons jusqu'à celle-ci passées en coupe d'Europe par le club (0 à 1)
  score           DOUBLE,
  PRIMARY KEY (player_id, season)
);
